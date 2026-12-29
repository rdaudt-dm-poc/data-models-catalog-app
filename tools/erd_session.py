"""One ERD editor run over one models repository.

A Session holds the base side of the diagram (the fork point from main, read once),
reads the working files on demand, applies edits to disk, and keeps the layout the
user drew in a file inside the git directory (only in memory when the root is not a
git clone). An edit that fails part-way puts back every file it touched. Methods are safe to call from several
threads; poll() is meant for one background thread.
"""

import hashlib
from dataclasses import replace
import datetime
import fnmatch
import json
import math
import os
import subprocess
import tempfile
import threading
from pathlib import Path

from tools.check_parse import parse_errors
from tools.erd_data import build_diagram, merge_since
from tools.erd_edit import EditError, apply_edit
from tools.erd_scope import Scope, ScopeEmpty, ScopeError
from tools.erd_since import find_since
from tools.impact import LINEAGE
from tools import yamlio
from tools.layout import load_manifests, load_models, model_dir, platform_of, table_files
from tools.lineage import FileLineage
from tools.tags import load_optional
from tools.validate import model_errors

LAYOUT_FILE = "erd-layout.json"
MAX_PROBLEMS = 5
KEEP_DIGESTS = 8
TEMP_PREFIX = ".erd-"
SCOPE_EMPTIED = ("No tables match the chosen scope any more (the table you deleted was the only one). "
                 "Change the scope to see other tables.")
UNREADABLE = "\0unreadable\0"  # stands in for the text of a file that could not be read
IN_MEMORY = "Table positions are kept only while the editor is open: the models folder is not a git clone."
LAYOUT_UNREADABLE = "The saved table positions could not be read (the file is nested too deeply): they start afresh."


def _git(root: Path, *args: str) -> str | None:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 and done.stdout.strip() else None


def _git_files(root: Path, rev: str) -> dict[str, str] | None:
    """Every file under models/ at rev, like check_parse.model_files but with two git calls.

    None when git fails or an object is missing. Read-only.
    """
    listed = subprocess.run(["git", "ls-tree", "-r", "-z", rev, "--", "models"], cwd=root, capture_output=True)
    if listed.returncode != 0:
        return None
    entries = []  # (path, sha)
    for record in listed.stdout.decode("utf-8", "surrogateescape").split("\0"):
        if not record:
            continue
        meta, _, path = record.partition("\t")
        mode, kind, sha = meta.split()
        if kind != "blob":
            return None
        entries.append((path, sha))
    if not entries:
        return {}
    stdin = "".join(f"{sha}\n" for _, sha in entries).encode("ascii")
    done = subprocess.run(["git", "cat-file", "--batch"], cwd=root, input=stdin, capture_output=True)
    if done.returncode != 0:
        return None
    out, at, files = done.stdout, 0, {}
    for path, sha in entries:
        end = out.find(b"\n", at)
        header = out[at:end].split() if end >= 0 else []
        if len(header) != 3 or header[1] != b"blob" or header[0].decode("ascii", "replace") != sha:
            return None  # missing object or an unexpected record
        size = int(header[2])
        body = out[end + 1:end + 1 + size]
        if len(body) != size:
            return None
        files[path] = body.decode("utf-8", "surrogateescape")
        at = end + 1 + size + 1
    return files


def _lf(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _digest(files: dict[str, str]) -> str:
    h = hashlib.sha1()
    for path in sorted(files):
        h.update(path.encode("utf-8", "surrogateescape") + b"\0")
        h.update(files[path].encode("utf-8", "surrogateescape") + b"\0")
    return h.hexdigest()


def _read_files(root: Path) -> dict[str, str]:
    """Every file under models/, LF line endings; bytes that are not UTF-8 survive as surrogates."""
    out = {}
    for path in sorted((root / "models").rglob("*")):
        if path.is_file() and not (path.name.startswith(TEMP_PREFIX) and path.suffix == ".tmp"):
            try:
                text = _lf(path.read_bytes().decode("utf-8", "surrogateescape"))
            except FileNotFoundError:  # deleted while walking
                continue
            except OSError:
                text = UNREADABLE
            out[path.relative_to(root).as_posix()] = text
    return out


def _not_utf8(files: dict[str, str]) -> list[str]:
    return [f"{path} could not be read" if text == UNREADABLE else f"{path} is not valid UTF-8"
            for path, text in files.items()
            if text == UNREADABLE or any("\udc80" <= ch <= "\udcff" for ch in text)]


def _lineage():
    try:
        return FileLineage.from_file(LINEAGE)
    except Exception:  # the diagram is useful without impact
        return None


class Session:
    def __init__(self, root: Path, base_ref: str | None = None, since_ref: str | None = None):
        self.root = Path(root)
        self.notes: list[str] = []
        self._lock = threading.RLock()
        self._scope: Scope | None = None
        self._lineage = _lineage()
        self._catalog = load_optional(self.root)
        try:
            self._seen = _read_files(self.root)
        except OSError:
            self._seen = {}
        self._base = self._read_base(base_ref)
        self.since_note = ""
        self._since = self._read_since(base_ref, since_ref)
        self._problems: dict[str, list[str]] = {}  # content hash -> problems (empty: clean)
        self._built: tuple | None = None  # (hash, scope, diagram)
        self._last_good: dict | None = None
        self._models: tuple[str, list[dict]] | None = None
        self._deleted: set[str] = set()  # lower-case schema.name of tables this session deleted
        self._known: dict[str, dict] = {}  # model key -> last entry read cleanly
        self._memory_layout: dict | None = None  # the layout, when there is no git directory to keep it in
        if _git(self.root, "rev-parse", "--git-dir") is None:
            self._layout_path()  # says so in the notes from the start

    # -- base ---------------------------------------------------------------

    def _read_base(self, base_ref: str | None) -> dict[str, str]:
        for ref in ([base_ref] if base_ref else ["origin/main", "main"]):
            fork = _git(self.root, "merge-base", ref, "HEAD")
            if fork:
                files = _git_files(self.root, fork)
                if files is not None:
                    return {p: _lf(t) for p, t in files.items()}
        self.notes.append("No base branch found: changes are marked against the working files at start.")
        return dict(self._seen)

    def _read_since(self, base_ref: str | None, since_ref: str | None) -> dict[str, str] | None:
        """The files at my newest commit since the fork (or at since_ref); None when there is none."""
        sha, note = find_since(self.root, base_ref, since_ref)  # ValueError for an unknown since_ref
        self.since_note = note  # why there is no since side, for the caller to show; not a diagram note
        if sha is None:
            return None
        files = _git_files(self.root, sha)
        if files is None:
            self._note("Changes since your last save could not be read.")
            return None
        return {p: _lf(t) for p, t in files.items()}

    # -- working files ------------------------------------------------------

    def _read(self) -> dict[str, str]:
        with self._lock:
            return _read_files(self.root)

    def _try_read(self) -> tuple[dict[str, str] | None, str]:
        """(files, "") or (None, a message) when the tree cannot be walked."""
        try:
            return self._read(), ""
        except OSError as error:
            return None, "the model files could not be read"

    def _remember(self, digest: str, found: list[str]) -> list[str]:
        with self._lock:
            self._problems[digest] = found[:MAX_PROBLEMS]
            while len(self._problems) > KEEP_DIGESTS:
                del self._problems[next(iter(self._problems))]
            return self._problems[digest]

    def _problems_of(self, files: dict[str, str], digest: str) -> list[str]:
        with self._lock:
            if digest in self._problems:
                return self._problems[digest]
        found = _not_utf8(files) or parse_errors(files) or model_errors(files)
        return self._remember(digest, found)

    def models(self) -> list[dict]:
        files, failure = self._try_read()
        with self._lock:
            if files is None:
                return [{**m, "problem": failure} for m in (self._models[1] if self._models else [])]
            digest = _digest(files)
            if self._models and self._models[0] == digest:
                return self._models[1]
        unreadable: dict[str, str] = {}
        for message in _not_utf8(files):
            unreadable[message.split(" could not be")[0].split(" is not valid")[0]] = message
        for message in parse_errors({p: t for p, t in files.items() if p not in unreadable}):
            unreadable[message.split(": ")[0]] = message
        readable = {p: t for p, t in files.items() if p not in unreadable}
        broken = {model_dir(p): m for p, m in unreadable.items() if model_dir(p)}
        try:
            manifests = load_manifests(readable)
            counts: dict[str, int] = {}
            for path, model in load_models(readable).items():
                key = model_dir(path)
                if key and isinstance(model, dict) and model.get("id"):
                    counts[key] = counts.get(key, 0) + 1
            found = []
            for key in sorted({*manifests, *counts, *broken}):
                manifest = manifests.get(key) or {}
                entry = {"key": key, "platform": manifest.get("platform") or platform_of(key + "/x") or "",
                         "areas": {str(a): list(ids or []) for a, ids in (manifest.get("subject_areas") or {}).items()},
                         "tables": counts.get(key, 0)}
                if key in broken:  # keep what was last known for a model with an unreadable file
                    with self._lock:
                        last = self._known.get(key)
                    entry = {**(last or entry), "problem": broken[key]}
                else:
                    with self._lock:
                        self._known[key] = entry
                found.append(entry)
        except Exception:  # keep what was last known
            with self._lock:
                return [{**m, "problem": "the model files could not be parsed"} for m in (self._models[1] if self._models else [])]
        with self._lock:
            self._models = (digest, found)
        return found

    # -- scope and diagram --------------------------------------------------

    def set_scope(self, spec: dict) -> None:
        scope = Scope(model=spec.get("model"), tables=tuple(spec.get("tables") or ()),
                      areas=tuple(spec.get("areas") or ()), whole_model=bool(spec.get("whole_model")),
                      depth=int(spec.get("depth", 1)), allow_large=bool(spec.get("allow_large")))
        files, failure = self._try_read()
        digest = _digest(files) if files is not None else ""
        if files is not None and not self._problems_of(files, digest):
            diagram = self._build(files, scope)  # raises the scope error unchanged
            with self._lock:
                self._built = (digest, scope, diagram)
                self._last_good = diagram
        with self._lock:
            self._scope = scope
            self._deleted.clear()

    def _build(self, files: dict[str, str], scope: Scope | None) -> dict:
        title = (scope.model if scope else "") or ""
        diagram = build_diagram(self._base, files, lineage=self._lineage, title=title, scope=scope,
                                 catalog=self._catalog)
        if self._since is None:
            return diagram
        try:
            since = build_diagram(self._since, files, lineage=None, title=title, scope=scope)
            return merge_since(diagram, since)
        except Exception as error:  # the marks are extra: the diagram stands without them
            note = f"Changes since your last save could not be marked: {str(error)[:120] or type(error).__name__}."
            return {**diagram, "notes": [*(diagram.get("notes") or []), note]}

    def diagram(self) -> dict:
        """The diagram of the scope, with the session's own notes (base, layout) after the diagram's."""
        diagram = self._diagram()
        with self._lock:
            extra = [n for n in [*self.notes, self.since_note]
                     if n and n not in (diagram.get("notes") or [])]
        return {**diagram, "notes": [*(diagram.get("notes") or []), *extra]} if extra else diagram

    def _diagram(self) -> dict:
        files, failure = self._try_read()
        digest = _digest(files) if files is not None else ""
        with self._lock:
            scope = self._scope
            if files is not None and self._built and self._built[0] == digest and self._built[1] == scope:
                self._last_good = self._built[2]  # it may follow an emptied diagram
                self._forget_deleted(self._built[2])
                return dict(self._built[2])
        problems = [failure] if files is None else self._problems_of(files, digest)
        if not problems:
            try:
                diagram = self._build(files, scope)
            except ScopeEmpty as error:
                problems = [str(error)[:300]]
                kept = self._without_deleted(error, scope)
                if kept is not None:
                    return self._emptied(scope, files, kept)
            except ScopeError as error:
                problems = [str(error)[:300]]
            except Exception as error:  # diagram() must not raise for what is on disk
                problems = [f"the diagram could not be built: {str(error)[:200] or 'unexpected error'}"]
        if problems:
            with self._lock:
                good = self._last_good or {"version": 1, "title": (scope.model if scope else "") or "",
                                           "notes": list(self.notes), "models": []}
            return {**good, "problem": "; ".join(problems)}
        with self._lock:
            self._built = (digest, scope, diagram)
            self._last_good = diagram
            self._forget_deleted(diagram)
        return dict(diagram)

    def _forget_deleted(self, diagram: dict) -> None:
        """A name seen again in the diagram is not this session's deletion any more."""
        with self._lock:
            if self._deleted:
                self._deleted -= {n["name"].lower() for m in diagram["models"] for n in m["nodes"]}

    def _without_deleted(self, error: ScopeEmpty, scope: Scope | None) -> Scope | None:
        """The scope without the table patterns that name only tables this session deleted.

        None when some selector that matched nothing is not such a deleted name.
        """
        missed = getattr(error, "missed", None)
        with self._lock:
            gone = set(self._deleted)
        if not (missed and gone and scope) or not all(
                m in scope.tables and any(fnmatch.fnmatchcase(n, m.lower()) for n in gone) for m in missed):
            return None
        return replace(scope, tables=tuple(t for t in scope.tables if t not in missed))

    def _emptied(self, scope: Scope, files: dict[str, str], kept: Scope) -> dict:
        """The diagram of the scope minus the deleted tables; empty, with a plain problem, when none is left."""
        if kept.tables or kept.areas or kept.changed:
            try:
                diagram = self._build(files, kept)
            except ScopeError as error:
                return self._keep_last(scope, str(error)[:300])
            with self._lock:
                self._last_good = diagram
            return dict(diagram)
        empty = {"version": 1, "title": scope.model or "", "notes": list(self.notes), "models": []}
        with self._lock:
            self._last_good = empty
        return {**empty, "problem": SCOPE_EMPTIED}

    def _keep_last(self, scope: Scope, problem: str) -> dict:
        with self._lock:
            good = self._last_good or {"version": 1, "title": scope.model or "", "notes": list(self.notes),
                                       "models": []}
        return {**good, "problem": problem}

    def table(self, ident: str) -> dict:
        """The table or view whose id is `ident`, for the editing form. LookupError when there is none."""
        missing = LookupError(f"no table {ident}" if isinstance(ident, str) else "no table")
        if not isinstance(ident, str) or not ident:
            raise missing
        try:
            files = self._read()
        except OSError:
            raise missing from None
        for path, text in sorted(table_files(files).items()):
            if not model_dir(path) or ident not in text or text == UNREADABLE:
                continue
            if any("\udc80" <= ch <= "\udcff" for ch in text):
                continue  # not UTF-8
            try:
                data = yamlio.load(text)
            except Exception:
                continue
            if isinstance(data, dict) and data.get("id") == ident:
                return {"id": ident, "path": path, "kind": "view" if data.get("kind") == "view" else "table",
                        "data": _plain(data), "text": text}
        raise missing

    # -- editing ------------------------------------------------------------

    def edit(self, edit: dict) -> dict:
        with self._lock:
            try:
                files = _read_files(self.root)
            except OSError as error:
                raise EditError("the model files could not be read") from error
            before = _digest(files)
            bad = _not_utf8(files)
            if bad:
                raise EditError(f"{bad[0]}; fix it before editing")
            result = apply_edit(files, edit)
            gone = [files.get(path) for path, text in result.items()
                    if text is None and edit.get("op") == "delete_table"]  # a rename also removes a path
            made = [text for path, text in result.items() if text is not None and path not in files]
            crlf_removed = any("\r\n" in self._raw(p) for p, t in result.items() if t is None)
            changed = []
            saved = self._snapshot(result)  # before anything is written
            written: list[Path] = []
            # Writes first, then deletes. When any of them fails, every path of the edit is put
            # back as it was, so the tree never holds half an edit.
            try:
                for path, text in sorted(result.items(), key=lambda item: item[1] is None):
                    target = self.root / path
                    if text is None:
                        if target.exists() and not self._just_written(target, written):
                            target.unlink()
                        files.pop(path, None)
                    else:
                        raw = self._raw(path)
                        crlf = "\r\n" in raw if raw else crlf_removed
                        data = _lf(text)
                        self._write(target, (data.replace("\n", "\r\n") if crlf else data).encode("utf-8"))
                        written.append(target)
                        files[path] = data
                    changed.append(path)
            except BaseException:
                self._restore(saved)
                raise
            self._seen = files
            for text in made:  # a table created again is no longer deleted
                self._note_created(text)
            for text in gone:  # only after every write and delete succeeded
                self._note_deleted(text)
            if self._problems.get(before) == []:  # apply_edit refuses a folder that gains problems
                self._remember(_digest(files), [])
            return {"changed": sorted(changed)}

    def _snapshot(self, result: dict) -> dict[Path, bytes | None]:
        """The bytes of every path the edit touches (None: absent). Raises before anything is written."""
        saved: dict[Path, bytes | None] = {}
        for path in result:
            target = self.root / path
            try:
                saved[target] = target.read_bytes()
            except FileNotFoundError:
                saved[target] = None
        return saved

    def _restore(self, saved: dict[Path, bytes | None]) -> None:
        """Put every path back as the snapshot has it; best effort, it never raises."""
        for target, data in saved.items():
            try:
                if data is None:
                    if target.exists():
                        os.unlink(target)
                else:
                    self._write(target, data)
            except Exception:
                pass

    @staticmethod
    def _just_written(target: Path, written: list[Path]) -> bool:
        """True when target is a file this edit just wrote, maybe under another letter case."""
        for done in written:
            if str(done).casefold() == str(target).casefold():
                return True
            try:
                if os.path.samefile(done, target):
                    return True
            except (OSError, ValueError):
                pass
        return False

    @staticmethod
    def _table_name(text: str | None) -> str | None:
        try:
            data = yamlio.load(text or "")
            physical = data["physical"]
            return f"{physical['schema']}.{physical['name']}".lower() if physical.get("schema") else str(physical["name"]).lower()
        except Exception:
            return None

    def _note_deleted(self, text: str | None) -> None:
        name = self._table_name(text)
        if name:
            self._deleted.add(name)

    def _note_created(self, text: str) -> None:
        self._deleted.discard(self._table_name(text))

    def _raw(self, path: str) -> str:
        try:
            return (self.root / path).read_bytes().decode("utf-8", "replace")
        except OSError:
            return ""

    @staticmethod
    def _write(target: Path, data: bytes) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, temp = tempfile.mkstemp(dir=target.parent, prefix=TEMP_PREFIX, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            try:
                mode = target.stat().st_mode & 0o777
            except OSError:
                umask = os.umask(0)
                os.umask(umask)
                mode = 0o666 & ~umask
            os.chmod(temp, mode)
            os.replace(temp, target)
        except BaseException:
            try:
                os.unlink(temp)
            except OSError:
                pass
            raise

    # -- watching -----------------------------------------------------------

    def poll(self) -> bool:
        with self._lock:  # read and compare together, so an edit() cannot slip in between
            try:
                files = _read_files(self.root)
            except OSError:
                return False
            if files == self._seen:
                return False
            self._seen = files
            return True

    def changed_files(self) -> list[str]:
        files, _ = self._try_read()
        if files is None:
            return []
        return sorted(p for p in files.keys() | self._base.keys() if files.get(p) != self._base.get(p))

    def since_files(self) -> list[str]:
        """Paths whose text differs from the since side; [] when there is none or the tree cannot be read."""
        if self._since is None:
            return []
        files, _ = self._try_read()
        if files is None:
            return []
        return sorted(p for p in files.keys() | self._since.keys() if files.get(p) != self._since.get(p))

    # -- layout -------------------------------------------------------------

    def _note(self, text: str) -> None:
        with self._lock:
            if text not in self.notes:
                self.notes.append(text)

    def _layout_path(self) -> Path | None:
        """The layout file inside the git directory; None when the root is not a git clone."""
        named = None if self._memory_layout is not None else _git(self.root, "rev-parse", "--git-path", LAYOUT_FILE)
        if not named:
            with self._lock:
                if self._memory_layout is None:
                    self._memory_layout = {}
            self._note(IN_MEMORY)
            return None
        path = Path(named)
        return path if path.is_absolute() else self.root / path

    def _layout_raw(self) -> dict:
        path = self._layout_path()
        if path is None:
            with self._lock:
                return dict(self._memory_layout or {})
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        except RecursionError:
            self._note(LAYOUT_UNREADABLE)
            return {}
        return data if isinstance(data, dict) else {}

    def layout_get(self) -> dict:
        with self._lock:
            stored = self._layout_raw()
        known: dict[str, set[str]] = {}
        files, _ = self._try_read()
        for path, model in load_models_safe(files or {}).items():
            known.setdefault(model_dir(path), set()).add(model["id"])
        out = {}
        for key, positions in stored.items():
            if key in known and isinstance(positions, dict):
                kept = {i: p for i, p in positions.items() if i in known[key] and _point(p)}
                if kept:
                    out[key] = kept
        return out

    def layout_put(self, model: str, positions: dict) -> None:
        if not isinstance(positions, dict):
            raise ValueError("positions must be a mapping of table id to [x, y]")
        files, _ = self._try_read()
        if files is not None and model not in {model_dir(p) for p in files}:
            raise ValueError(f"no model {str(model)[:200]}")
        clean = {str(i): list(p) for i, p in positions.items() if _point(p)}
        with self._lock:
            stored = self._layout_raw()
            stored[model] = clean
            path = self._layout_path()
            if path is None:
                self._memory_layout = stored
                return
            self._write(path, json.dumps(stored, sort_keys=True, allow_nan=False).encode("utf-8"))


MAX_DEPTH = 200
MAX_COORD = 1e9  # a stored position is finite and within this many pixels of the origin


def _plain(value, _stack=(), _depth=0):
    """A JSON-safe copy of parsed YAML: str keys, ISO dates, decoded bytes, lists, finite numbers.

    A container that contains itself (a YAML anchor cycle) and anything nested deeper
    than MAX_DEPTH becomes None.
    """
    if isinstance(value, (dict, list, tuple, set, frozenset)):
        if id(value) in _stack or _depth >= MAX_DEPTH:
            return None
        _stack = (*_stack, id(value))
        _depth += 1
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (datetime.date, datetime.datetime)):  # datetime is a date
        return value.isoformat()
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).decode("utf-8", "replace")
    if isinstance(value, dict):
        return {k if isinstance(k, str) else str(_plain(k, _stack, _depth)): _plain(v, _stack, _depth)
                for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_plain(v, _stack, _depth) for v in value]
    return str(value)


def _point(value) -> bool:
    return (isinstance(value, (list, tuple)) and len(value) == 2
            and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                    and (isinstance(v, int) or math.isfinite(v)) and -MAX_COORD <= v <= MAX_COORD for v in value))


def load_models_safe(files: dict[str, str]) -> dict[str, dict]:
    try:
        loaded = load_models(files)
    except Exception:
        return {}
    return {p: m for p, m in loaded.items() if model_dir(p) and isinstance(m, dict) and m.get("id")}
