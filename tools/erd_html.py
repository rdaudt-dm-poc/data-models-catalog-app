"""Build the self-contained ERD page. The diagram comes from a pull request: untrusted."""
import argparse
import html
import json
import re
import sys
from pathlib import Path

import yaml

from tools import erd_scope
from tools.check_parse import load_change, parse_errors
from tools.erd_data import build_diagram
from tools.erd_scope import PageTooLarge, Scope, ScopeError, ScopeTooLarge
from tools.impact import LINEAGE, _safe
from tools.lineage import FileLineage
from tools.paths import models_root
from tools.tags import load_optional
from tools.preview import working_files
from tools.validate import model_errors

MARKER = "<!-- erd-preview -->"
MAX_COMMENT = 60000
MAX_REASONS = 10

ASSETS = Path(__file__).parent / "erd_assets"

_ESCAPES = {"<": "\\u003c", ">": "\\u003e", "&": "\\u0026", "\u2028": "\\u2028", "\u2029": "\\u2029"}


def _asset(name: str) -> str:
    return (ASSETS / name).read_text(encoding="utf-8")


def embed_json(diagram: dict) -> str:
    """JSON safe inside a script element: no raw <, > or & and no line separators."""
    text = json.dumps(diagram, ensure_ascii=True, allow_nan=False)  # NaN and Infinity are not JSON
    return re.sub("[<>&\u2028\u2029]", lambda m: _ESCAPES[m.group()], text)


def render_page(diagram: dict) -> str:
    values = {
        "TITLE": html.escape(str(diagram.get("title", "")), quote=True),
        "CSS": _asset("erd.css"),
        "JS": _asset("layout.js") + "\n" + _asset("erd.js"),
        "DATA": embed_json({**diagram, "limits": {"detail_below": erd_scope.DETAIL_BELOW}}),
    }
    # One pass, so text inserted for one slot is never scanned for another slot.
    return re.sub(r"\{\{(TITLE|CSS|JS|DATA)\}\}", lambda m: values[m.group(1)], _asset("page.html"))


_SPAN = re.compile(r"`[^`]*`")
_REF = re.compile(r"[0-9A-Za-z][0-9A-Za-z_./^~-]{0,199}")


def render_editor_page() -> str:
    """The editor page: a form panel and the diagram, with no embedded data (the page fetches it)."""
    values = {
        "TITLE": "ERD editor",
        "CSS": _asset("erd.css") + "\n" + _asset("editor.css"),
        "JS": _asset("layout.js") + "\n" + _asset("erd.js") + "\n" + _asset("editor.js"),
    }
    # One pass, like render_page.
    return re.sub(r"\{\{(TITLE|CSS|JS)\}\}", lambda m: values[m.group(1)], _asset("editor.html"))


def _plain(text: str) -> str:
    """One line. Outside code spans, drop what could make links, images, mentions or markup."""
    text = " ".join(re.sub(r"[|<>\r\n]", " ", str(text)).split())
    parts, last = [], 0
    for span in _SPAN.finditer(text):
        parts.append(re.sub(r"[\[\]@`]", "", text[last:span.start()]))
        parts.append(span.group())
        last = span.end()
    parts.append(re.sub(r"[\[\]@`]", "", text[last:]))
    return "".join(parts)


def reasons_text(reasons: list[str]) -> str:
    """Up to MAX_REASONS reasons, each shown as code, then how many more there were."""
    shown = "; ".join(_safe(r[:300]) for r in reasons[:MAX_REASONS])
    more = len(reasons) - MAX_REASONS
    return shown + (f"; ...and {more} more" if more > 0 else "")


def preview_comment(url: str | None, problem: str | None) -> str:
    lines = [MARKER]
    if url:
        lines.append(f"ERD preview: {re.sub(r'[^A-Za-z0-9:/._~%?=&#+-]', '', str(url))}")
    if problem:
        lines.append(f"No ERD preview: {_plain(problem)}")
    if not url and not problem:
        lines.append("ERD preview built.")
    text = "\n".join(lines) + "\n"
    if len(text) > MAX_COMMENT:  # cut on a line boundary so no code span is left open
        text = text[:MAX_COMMENT].rsplit("\n", 1)[0] + "\n"
    return text


def _write_page(diagram: dict, out: str) -> None:
    page = render_page(diagram)  # first: a failed render or an oversize page leaves no folder behind
    erd_scope.check_page(page)
    folder = Path(out)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "index.html").write_text(page, encoding="utf-8", newline="\n")


def _lineage(report: bool = False):
    try:
        return FileLineage.from_file(LINEAGE)
    except Exception as error:  # the page is useful without impact
        if report:
            print(f"erd_html: lineage not read, impact omitted ({type(error).__name__})", file=sys.stderr)
        return None


def _pr_mode(args) -> tuple[str | None, str | None]:
    """Build the page for a pull request. Returns (url, problem); never raises."""
    try:
        for ref in (args.base, args.head):
            if not _REF.fullmatch(ref):
                return None, "BASE and HEAD must each be a commit id or a branch name"
        base, head = load_change(args.base, args.head)
        if all(base.get(p) == head.get(p) for p in base.keys() | head.keys()):
            return None, "No model files changed."
        failed = ([f"base: {e}" for e in parse_errors(base)] + [f"head: {e}" for e in parse_errors(head)])
        if failed:
            return None, "the model files do not parse: " + reasons_text(failed)
        invalid = model_errors(head)
        if invalid:
            return None, "the model-schema check fails: " + reasons_text(invalid)
        scope = None
        if args.depth is not None:
            scope = Scope(changed=True, depth=args.depth, allow_large=True)
        diagram = build_diagram(base, head, lineage=_lineage(), title="ERD preview", scope=scope,
                                 catalog=load_optional(models_root()))
        if not diagram["models"]:
            return None, "No table, column or relationship changed, so there is nothing to draw."
        _write_page(diagram, args.out)
        return args.url, None
    except ScopeTooLarge as error:
        return None, (f"{_safe(str(error)[:300])} Preview it with python -m tools.erd_html --model "
                      "models/PLATFORM/MODEL --table PATTERN --out DIR")
    except PageTooLarge as error:
        return None, f"{error}. Use python -m tools.erd_html --model models/PLATFORM/MODEL --table PATTERN --out DIR"
    except Exception as error:  # untrusted input: report it, never fail the PR
        return None, f"the preview could not be built: {_safe(f'{type(error).__name__}: {str(error)[:300]}')}"


def _browse_mode(args) -> int:
    try:
        files = working_files(models_root())
        scope = Scope(model=args.model, tables=tuple(args.table), areas=tuple(args.area),
                      whole_model=not (args.table or args.area),
                      depth=1 if args.depth is None else args.depth, allow_large=args.allow_large)
        # Same text on both sides: nothing is marked changed.
        diagram = build_diagram(files, files, lineage=_lineage(report=True), title=args.model, scope=scope,
                                 catalog=load_optional(models_root()))
        if not diagram["models"]:
            raise ScopeError("nothing to show")
        _write_page(diagram, args.out)
    except (ScopeError, OSError, ValueError, yaml.YAMLError) as error:
        print(f"erd_html: {type(error).__name__}: {error}", file=sys.stderr)
        return 2
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.erd_html")
    parser.add_argument("base", nargs="?")
    parser.add_argument("head", nargs="?")
    parser.add_argument("--out", required=True)
    parser.add_argument("--comment-out")
    parser.add_argument("--url")
    parser.add_argument("--model")
    parser.add_argument("--table", action="append", default=[])
    parser.add_argument("--area", action="append", default=[])
    parser.add_argument("--depth", type=int)
    parser.add_argument("--allow-large", action="store_true")
    args = parser.parse_args(argv)

    if args.model:
        if args.base or args.head or args.comment_out or args.url:
            parser.error("--model cannot be combined with BASE HEAD, --comment-out or --url")
        return _browse_mode(args)
    if not (args.base and args.head):
        parser.error("give BASE HEAD, or --model")
    if args.table or args.area or args.allow_large:
        parser.error("--table, --area and --allow-large need --model")
    url, problem = _pr_mode(args)
    text = preview_comment(url, problem)
    if args.comment_out:
        Path(args.comment_out).write_text(text, encoding="utf-8", newline="\n")
    print(text.encode("ascii", "backslashreplace").decode(), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
