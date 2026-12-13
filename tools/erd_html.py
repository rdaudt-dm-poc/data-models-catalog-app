"""Build the self-contained ERD page. The diagram comes from a pull request: untrusted."""
import argparse
import html
import json
import re
import sys
from pathlib import Path

from tools import erd_scope
from tools.check_parse import load_change, parse_errors
from tools.erd_data import build_diagram
from tools.erd_scope import Scope, ScopeError, ScopeTooLarge
from tools.impact import LINEAGE, _safe
from tools.lineage import FileLineage
from tools.paths import models_root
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
    text = json.dumps(diagram, ensure_ascii=True)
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


def _plain(text: str) -> str:
    """One line, with what could form markup removed (same rule as impact._safe, without the code span)."""
    return " ".join(re.sub(r"[|<>\r\n]", " ", str(text)).split())


def reasons_text(reasons: list[str]) -> str:
    """Up to MAX_REASONS reasons, each shown as code, then how many more there were."""
    shown = "; ".join(_safe(r[:300]) for r in reasons[:MAX_REASONS])
    more = len(reasons) - MAX_REASONS
    return shown + (f"; ...and {more} more" if more > 0 else "")


def preview_comment(url: str | None, problem: str | None) -> str:
    lines = [MARKER]
    if url:
        lines.append(f"ERD preview: {_plain(url)}")
    if problem:
        lines.append(f"No ERD preview: {_plain(problem)}")
    if not url and not problem:
        lines.append("ERD preview built.")
    return ("\n".join(lines))[:MAX_COMMENT - 1] + "\n"


def _write_page(diagram: dict, out: str) -> None:
    folder = Path(out)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "index.html").write_text(render_page(diagram), encoding="utf-8", newline="\n")


def _lineage():
    try:
        return FileLineage.from_file(LINEAGE)
    except Exception:  # the page is useful without impact
        return None


def _pr_mode(args) -> tuple[str | None, str | None]:
    """Build the page for a pull request. Returns (url, problem); never raises."""
    try:
        base, head = load_change(args.base, args.head)
        failed = ([f"base: {e}" for e in parse_errors(base)] + [f"head: {e}" for e in parse_errors(head)])
        if failed:
            return None, "the model files do not parse: " + reasons_text(failed)
        invalid = model_errors(head)
        if invalid:
            return None, "the model-schema check fails: " + reasons_text(invalid)
        if all(base.get(p) == head.get(p) for p in base.keys() | head.keys()):
            return None, "No model files changed."
        scope = None
        if args.depth is not None:
            scope = Scope(changed=True, depth=args.depth, allow_large=True)
        diagram = build_diagram(base, head, lineage=_lineage(), title="ERD preview", scope=scope)
        if not diagram["models"]:
            return None, "the change loads no tables."
        _write_page(diagram, args.out)
        return args.url, None
    except ScopeTooLarge as error:
        return None, (f"{error}. Preview it with python -m tools.erd_html --model "
                      "models/<platform>/<model> --table PATTERN --out DIR")
    except Exception as error:  # untrusted input: report it, never fail the PR
        return None, f"the preview could not be built ({type(error).__name__}: {str(error)[:300]})"


def _browse_mode(args) -> int:
    try:
        files = working_files(models_root())
        scope = Scope(model=args.model, tables=tuple(args.table), areas=tuple(args.area),
                      whole_model=not (args.table or args.area),
                      depth=1 if args.depth is None else args.depth, allow_large=args.allow_large)
        # Same text on both sides: nothing is marked changed.
        diagram = build_diagram(files, files, lineage=_lineage(), title=args.model, scope=scope)
        if not diagram["models"]:
            raise ScopeError("nothing to show")
        _write_page(diagram, args.out)
    except Exception as error:
        print(f"erd_html: {error}", file=sys.stderr)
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
