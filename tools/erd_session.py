"""One ERD editor run over one models repository.

A Session holds the base side of the diagram (the fork point from main, read once),
reads the working files on demand, applies edits to disk, and keeps the layout the
user drew in a file inside the git directory. Methods are safe to call from several
threads; poll() is meant for one background thread.
"""

import hashlib
import json
import os
import subprocess
import tempfile
import threading
from pathlib import Path

from tools.check_parse import model_files, parse_errors
from tools.erd_data import build_diagram
from tools.erd_edit import EditError, apply_edit
from tools.erd_scope import Scope, ScopeError
from tools.impact import LINEAGE
from tools.layout import load_manifests, load_models, model_dir, platform_of
from tools.lineage import FileLineage
from tools.validate import model_errors

LAYOUT_FILE = "erd-layout.json"
MAX_PROBLEMS = 5
KEEP_DIGESTS = 8
TEMP_PREFIX = ".erd-"


def _git(root: Path, *args: str) -> str | None:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 and done.stdout.strip() else None


def _lf(text: str) -> str:
    return text.replace("\r\n", "\n")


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
            text = path.read_bytes().decode("utf-8", "surrogateescape")
            out[path.relative_to(root).as_posix()] = text.replace("\r\n", "\n").replace("\r", "\n")
    return out


def _not_utf8(files: dict[str, str]) -> list[str]:
    return [f"{path} is not valid UTF-8" for path, text in files.items()
            if any("\udc80" <= ch <= "\udcff" for ch in text)]


def _lineage():
    try:
        return FileLineage.from_file(LINEAGE)
    except Exception:  # the diagram is useful without impact
        return None


class Session:
    def __init__(self, root: Path, base_ref: str | None = None):
        self.root = Path(root)
        self.notes: list[str] = []
        self._lock = threading.RLock()
        self._scope: Scope | None = None
        self._lineage = _lineage()
        self._seen = _read_files(self.root)
        self._base = self._read_base(base_ref)
        self._problems: dict[str, list[str]] = {}  # content hash -> problems (empty: clean)
        self._built: tuple | None = None  # (hash, scope, diagram)
        self._last_good: dict | None = None
        self._models: tuple[str, list[dict]] | None = None

    # -- base ---------------------------------------------------------------

    def _read_base(self, base_ref: str | None) -> dict[str, str]:
        for ref in ([base_ref] if base_ref else ["origin/main", "main"]):
            fork = _git(self.root, "merge-base", ref, "HEAD")
            if fork:
                return {p: _lf(t) for p, t in model_files(fork, self.root).items()}
        self.notes.append("No base branch found: changes are marked against the working files at start.")
        return dict(self._seen)

    # -- working files ------------------------------------------------------

    def _read(self) -> dict[str, str]:
        with self._lock:
            return _read_files(self.root)

    def _problems_of(self, files: dict[str, str], digest: str) -> list[str]:
        with self._lock:
            if digest in self._problems:
                return self._problems[digest]
        found = _not_utf8(files) or parse_errors(files) or model_errors(files)
        with self._lock:
            self._problems[digest] = found[:MAX_PROBLEMS]
            while len(self._problems) > KEEP_DIGESTS:
                del self._problems[next(iter(self._problems))]
            return self._problems[digest]

    def models(self) -> list[dict]:
        files = self._read()
        unreadable = {p.split(" is not valid")[0] for p in _not_utf8(files)} | {e.split(": ")[0] for e in parse_errors(files)}
        files = {p: t for p, t in files.items() if p not in unreadable}
        digest = _digest(files)
        with self._lock:
            if self._models and self._models[0] == digest:
                return self._models[1]
        try:
            manifests = load_manifests(files)
            counts: dict[str, int] = {}
            for path, model in load_models(files).items():
                key = model_dir(path)
                if key and isinstance(model, dict) and model.get("id"):
                    counts[key] = counts.get(key, 0) + 1
            found = []
            for key in sorted({*manifests, *counts}):
                manifest = manifests.get(key) or {}
                found.append({"key": key, "platform": manifest.get("platform") or platform_of(key + "/x") or "",
                              "areas": {str(a): list(ids or []) for a, ids in (manifest.get("subject_areas") or {}).items()},
                              "tables": counts.get(key, 0)})
        except Exception:  # unparsable files: keep what was last known
            with self._lock:
                return self._models[1] if self._models else []
        with self._lock:
            self._models = (digest, found)
        return found

    # -- scope and diagram --------------------------------------------------

    def set_scope(self, spec: dict) -> None:
        scope = Scope(model=spec.get("model"), tables=tuple(spec.get("tables") or ()),
                      areas=tuple(spec.get("areas") or ()), whole_model=bool(spec.get("whole_model")),
                      depth=int(spec.get("depth", 1)), allow_large=bool(spec.get("allow_large")))
        files = self._read()
        digest = _digest(files)
        if not self._problems_of(files, digest):
            diagram = self._build(files, scope)  # raises the scope error unchanged
            with self._lock:
                self._built = (digest, scope, diagram)
                self._last_good = diagram
        with self._lock:
            self._scope = scope

    def _build(self, files: dict[str, str], scope: Scope | None) -> dict:
        return build_diagram(self._base, files, lineage=self._lineage,
                             title=(scope.model if scope else "") or "", scope=scope)

    def diagram(self) -> dict:
        files = self._read()
        digest = _digest(files)
        with self._lock:
            scope = self._scope
            if self._built and self._built[0] == digest and self._built[1] == scope:
                return dict(self._built[2])
        problems = self._problems_of(files, digest)
        if not problems:
            try:
                diagram = self._build(files, scope)
            except ScopeError as error:
                problems = [f"{type(error).__name__}: {str(error)[:300]}"]
            except Exception as error:  # diagram() must not raise for what is on disk
                problems = [f"the diagram could not be built: {type(error).__name__}: {str(error)[:200]}"]
        if problems:
            with self._lock:
                good = self._last_good or {"version": 1, "title": (scope.model if scope else "") or "",
                                           "notes": list(self.notes), "models": []}
            return {**good, "problem": "; ".join(problems)}
        with self._lock:
            self._built = (digest, scope, diagram)
            self._last_good = diagram
        return dict(diagram)

    # -- editing ------------------------------------------------------------

    def edit(self, edit: dict) -> dict:
        with self._lock:
            files = _read_files(self.root)
            before = _digest(files)
            bad = _not_utf8(files)
            if bad:
                raise EditError(f"{bad[0]}; fix it before editing")
            result = apply_edit(files, edit)
            crlf_removed = any("\r\n" in self._raw(p) for p, t in result.items() if t is None)
            changed = []
            # Writes first, then deletes. A multi-file edit is not atomic across files:
            # a failure part-way leaves the files already written in place.
            for path, text in sorted(result.items(), key=lambda item: item[1] is None):
                target = self.root / path
                if text is None:
                    if target.exists():
                        target.unlink()
                    files.pop(path, None)
                else:
                    raw = self._raw(path)
                    crlf = "\r\n" in raw if raw else crlf_removed
                    data = _lf(text)
                    self._write(target, (data.replace("\n", "\r\n") if crlf else data).encode("utf-8"))
                    files[path] = data
                changed.append(path)
            self._seen = files
            if self._problems.get(before) == []:  # apply_edit refuses a folder that gains problems
                self._problems[_digest(files)] = []
            return {"changed": sorted(changed)}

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
        files = self._read()
        return sorted(p for p in files.keys() | self._base.keys() if files.get(p) != self._base.get(p))

    # -- layout -------------------------------------------------------------

    def _layout_path(self) -> Path:
        named = _git(self.root, "rev-parse", "--git-path", LAYOUT_FILE) or f".git/{LAYOUT_FILE}"
        path = Path(named)
        return path if path.is_absolute() else self.root / path

    def _layout_raw(self) -> dict:
        try:
            data = json.loads(self._layout_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def layout_get(self) -> dict:
        with self._lock:
            stored = self._layout_raw()
        known: dict[str, set[str]] = {}
        for path, model in load_models_safe(self._read()).items():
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
        clean = {str(i): list(p) for i, p in positions.items() if _point(p)}
        with self._lock:
            stored = self._layout_raw()
            stored[model] = clean
            path = self._layout_path()
            self._write(path, json.dumps(stored, sort_keys=True).encode("utf-8"))


def _point(value) -> bool:
    return (isinstance(value, (list, tuple)) and len(value) == 2
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value))


def load_models_safe(files: dict[str, str]) -> dict[str, dict]:
    try:
        loaded = load_models(files)
    except Exception:
        return {}
    return {p: m for p, m in loaded.items() if model_dir(p) and isinstance(m, dict) and m.get("id")}
