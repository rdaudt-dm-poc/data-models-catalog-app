"""python -m tools.erd_editor: start the ERD editor on the models repository.

Prints one stdout line, `ERD editor: http://127.0.0.1:<port>/`, once the port is
bound; everything else goes to stderr. Exit 0 after Ctrl+C, 2 for a bad scope, a
missing models folder, no models, or a port that is out of range or in use.

main(argv, on_server=None): on_server(server) is called with the ErdServer after the
URL line is printed and before serving starts; tests use it to stop the server with
server.shutdown() (call it only after the server answered a request).
"""

import argparse
import sys
import webbrowser

from tools.erd_html import render_editor_page
from tools.erd_scope import ScopeError
from tools.erd_server import HOST, make_server
from tools.erd_session import Session
from tools.paths import models_root, pin_warning


def _fail(message: str) -> int:
    print(f"erd_editor: {message}", file=sys.stderr)
    return 2


def main(argv: list[str] | None = None, on_server=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.erd_editor")
    parser.add_argument("--model")
    parser.add_argument("--table", action="append", default=[])
    parser.add_argument("--area", action="append", default=[])
    parser.add_argument("--depth", type=int)
    parser.add_argument("--allow-large", action="store_true")
    parser.add_argument("--base")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)

    if not 0 <= args.port <= 65535:
        return _fail(f"--port must be between 0 and 65535, not {args.port}")
    if (args.table or args.area or args.depth is not None or args.allow_large) and not args.model:
        parser.error("--table, --area, --depth and --allow-large need --model")

    root = models_root()
    if not (root / "models").is_dir():
        return _fail(f"no models folder in {root}")
    warning = pin_warning(root)
    if warning:
        print(warning, file=sys.stderr)

    session = Session(root, base_ref=args.base)
    if not session.models():
        return _fail(f"no models found in {root}")
    preselected = bool(args.model)
    if preselected:
        spec = {"model": args.model, "tables": args.table, "areas": args.area,
                "whole_model": not (args.table or args.area),
                "depth": 1 if args.depth is None else args.depth, "allow_large": args.allow_large}
        try:
            session.set_scope(spec)
        except ScopeError as error:
            return _fail(str(error))
        except (ValueError, TypeError) as error:
            return _fail(f"the scope is not valid: {error}")

    try:
        server = make_server(session, render_editor_page, args.port, scoped=preselected)
    except OSError as error:
        return _fail(f"cannot listen on port {args.port}: {error.strerror or error}")
    url = f"http://{HOST}:{server.server_address[1]}/"
    try:
        print(f"ERD editor: {url}", flush=True)
        if on_server:
            on_server(server)
        if not args.no_browser:
            try:
                webbrowser.open(url)
            except Exception:
                pass
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    finally:
        server.stop.set()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
