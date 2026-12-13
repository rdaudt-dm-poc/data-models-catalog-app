"""Build the self-contained ERD page. The diagram comes from a pull request: untrusted."""
import html
import json
import re
from pathlib import Path

from tools import erd_scope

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
