"""Localhost HTTP server for the ERD editor: wraps one Session, JSON in and out.

A 413 (body over 1 MiB) is sent from the Content-Length header without reading the
body, so a client that is still uploading may see a connection reset instead.

Binds 127.0.0.1 only. Every request is checked against DNS rebinding (Host) and
cross-site requests (Origin); writes must be application/json. The page itself comes
from a factory, so the server does not know the template.
"""

import json
import select
import socket
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable
from urllib.parse import parse_qs, urlsplit

from tools import erd_scope
from tools.erd_edit import EditError
from tools.erd_html import embed_json
from tools.erd_scope import ScopeEmpty, ScopeError, ScopeNeedsConfirmation, ScopeTooLarge
from tools.erd_session import Session

HOST = "127.0.0.1"
MAX_BODY = 1024 * 1024
MAX_ID = 300  # longest table id the table route accepts
KEEPALIVE = 15.0  # seconds between ':' comment lines on an event stream
POLL_INTERVAL = 1.0
REQUEST_TIMEOUT = 10.0  # seconds a client may stall while sending a request
WRITE_FAILED = "the file could not be written; is it open in another program?"
TICK = 0.25  # how often a stream wakes to look for a closed connection or a stop


class _Quiet(Exception):
    """Raised inside a handler to end the request without a response (connection is closed)."""


def _refuse_constant(name: str):
    raise ValueError(f"{name} is not allowed")


class ErdServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, session: Session, page_factory: Callable[[], str], port: int = 0,
                 poll_interval: float = POLL_INTERVAL, request_timeout: float = REQUEST_TIMEOUT,
                 scoped: bool = False):
        self.session = session
        self.page_factory = page_factory
        self.poll_interval = poll_interval
        self.request_timeout = request_timeout
        self.scoped = scoped  # True once a scope was accepted (or the caller set one beforehand)
        self.stop = threading.Event()
        self._changes = threading.Condition()
        self._count = 0
        self._poller: threading.Thread | None = None
        super().__init__((HOST, port), _Handler)

    # -- change notification ------------------------------------------------

    def announce(self) -> None:
        with self._changes:
            self._count += 1
            self._changes.notify_all()

    def count(self) -> int:
        with self._changes:
            return self._count

    def wait_change(self, seen: int, timeout: float) -> int:
        """Block up to timeout for a change after `seen` or for stop; returns the current count."""
        with self._changes:
            if self._count == seen and not self.stop.is_set():
                self._changes.wait(timeout)
            return self._count

    def _poll_loop(self) -> None:
        while not self.stop.wait(self.poll_interval):
            try:
                if self.session.poll():
                    self.announce()
            except Exception:  # a failed poll must not end the watcher
                pass

    # -- lifecycle ----------------------------------------------------------

    def serve_forever(self, poll_interval: float = 0.5) -> None:
        self.stop.clear()
        self._poller = threading.Thread(target=self._poll_loop, name="erd-poller", daemon=True)
        self._poller.start()
        try:
            super().serve_forever(poll_interval)
        finally:
            self.stop.set()
            with self._changes:
                self._changes.notify_all()
            self._poller.join(5)

    def shutdown(self) -> None:
        self.stop.set()  # ends the event streams first
        with self._changes:
            self._changes.notify_all()
        super().shutdown()

    def handle_error(self, request, client_address) -> None:
        pass  # never print a stack trace


def make_server(session: Session, page_factory: Callable[[], str], port: int = 0,
                poll_interval: float = POLL_INTERVAL, request_timeout: float = REQUEST_TIMEOUT,
                scoped: bool = False) -> ErdServer:
    """scoped=True: the caller already called session.set_scope, so /api/diagram answers at once."""
    return ErdServer(session, page_factory, port, poll_interval, request_timeout, scoped)


class _Handler(BaseHTTPRequestHandler):
    server: ErdServer
    protocol_version = "HTTP/1.1"
    server_version = "erd"
    sys_version = ""

    def setup(self) -> None:
        self.timeout = self.server.request_timeout
        super().setup()

    def log_message(self, format, *args) -> None:
        pass

    # -- response helpers ---------------------------------------------------

    def _headers(self, status: int, content_type: str, length: int | None, extra: dict | None = None) -> None:
        self.sent = True
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        for name, value in (extra or {}).items():
            self.send_header(name, value)
        self.end_headers()

    def _send(self, status: int, body: bytes, content_type: str, extra: dict | None = None) -> None:
        self._headers(status, content_type, len(body), extra)
        self.wfile.write(body)

    def _json(self, status: int, payload, extra: dict | None = None) -> None:
        self._send(status, embed_json(payload).encode("ascii"), "application/json; charset=utf-8", extra)

    def _fail(self, status: int, message: str, **more) -> None:
        self._json(status, {"error": message, **more})

    # -- request entry ------------------------------------------------------

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def do_PUT(self):
        self._handle("PUT")

    def do_DELETE(self):
        self._handle("DELETE")

    def do_PATCH(self):
        self._handle("PATCH")

    def do_HEAD(self):
        self._handle("HEAD")

    def do_OPTIONS(self):
        self._handle("OPTIONS")

    def _handle(self, method: str) -> None:
        self.sent = False
        self.drained = False  # True once the request body was read
        try:
            self._dispatch(method)
        except (ConnectionError, TimeoutError, socket.timeout, _Quiet):
            self.close_connection = True  # a network problem: nobody to answer
        except Exception:  # includes a real I/O error from the session
            self.close_connection = True
            if not self.sent:
                try:
                    self._fail(500, "internal error")
                except Exception:
                    pass

    def _dispatch(self, method: str) -> None:
        port = self.server.server_address[1]
        hosts = self.headers.get_all("Host") or []
        host = hosts[0] if len(hosts) == 1 else None
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return self._refuse(403, "forbidden host")
        origin = self.headers.get("Origin")
        if origin is not None and origin != f"http://{host}":
            return self._refuse(403, "forbidden origin")
        path = urlsplit(self.path).path
        if (self.headers.get("Sec-Fetch-Site") or "").lower() == "cross-site":
            # Only a top-level navigation to the page itself (a clicked link) may come from another site.
            navigation = (method == "GET" and path == "/"
                          and (self.headers.get("Sec-Fetch-Mode") or "").lower() == "navigate"
                          and (self.headers.get("Sec-Fetch-Dest") or "").lower() == "document")
            if not navigation:
                return self._refuse(403, "forbidden origin")
        routes = self._routes()
        if path not in routes:
            return self._refuse(404, "not found")
        allowed = routes[path]
        if method not in allowed:
            return self._refuse(405, "method not allowed", {"Allow": ", ".join(allowed)})
        body = None
        if method in ("POST", "PUT"):
            body = self._read_json()
            if body is None:
                return
        allowed[method](body)

    def _refuse(self, status: int, message: str, extra: dict | None = None) -> None:
        """Answer and close. A body of at most MAX_BODY is read first: closing a socket with
        unread data makes Windows send a reset, which can discard the answer at the client."""
        self.close_connection = True
        self._drain()
        body = embed_json({"error": message}).encode("ascii")
        self._headers(status, "application/json; charset=utf-8", len(body), {**(extra or {}), "Connection": "close"})
        self.wfile.write(body)
        self.wfile.flush()
        try:
            self.connection.shutdown(socket.SHUT_WR)
        except OSError:
            pass

    def _drain(self) -> None:
        if self.drained or self.headers.get("Transfer-Encoding"):
            return
        self.drained = True
        length = self.headers.get("Content-Length")
        if not length or not (length.isascii() and length.isdigit()) or len(length) > 7 or int(length) > MAX_BODY:
            return  # nothing to read, or too much: the 413 answer is sent without reading it
        try:
            self.rfile.read(int(length))
        except (OSError, ValueError):
            pass

    def _read_json(self):
        """The parsed JSON object of a POST/PUT body, or None after an error response was sent."""
        kind = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if kind != "application/json":
            return self._refuse(415, "content type must be application/json")
        if self.headers.get("Transfer-Encoding"):
            return self._refuse(400, "chunked bodies are not accepted")
        length = self.headers.get("Content-Length")
        if length is None or not (length.isascii() and length.isdigit()):
            return self._refuse(411, "content length required")
        if len(length) > 7 or int(length) > MAX_BODY:
            return self._refuse(413, "request body too large")
        self.drained = True
        try:
            data = self.rfile.read(int(length))
        except (socket.timeout, TimeoutError):
            raise _Quiet from None
        if len(data) != int(length):
            raise _Quiet
        try:
            parsed = json.loads(data.decode("utf-8"), parse_constant=_refuse_constant)
        except (ValueError, RecursionError):
            return self._refuse(400, "body is not valid JSON")
        if not isinstance(parsed, dict):
            return self._refuse(400, "body must be a JSON object")
        return parsed

    # -- routes -------------------------------------------------------------

    def _routes(self) -> dict[str, dict[str, Callable]]:
        return {
            "/": {"GET": self._page},
            "/api/models": {"GET": self._models},
            "/api/scope": {"POST": self._scope},
            "/api/diagram": {"GET": self._diagram},
            "/api/table": {"GET": self._table},
            "/api/edit": {"POST": self._edit},
            "/api/layout": {"GET": self._layout_get, "PUT": self._layout_put},
            "/api/events": {"GET": self._events},
        }

    def _page(self, _):
        self._send(200, self.server.page_factory().encode("utf-8"), "text/html; charset=utf-8")

    def _models(self, _):
        self._json(200, {"models": self.server.session.models()})

    def _payload(self) -> dict:
        if not self.server.scoped:
            return {"diagram": None, "needs_scope": True}
        session = self.server.session
        # A copy: the Session's cached diagram is shared and must not gain page-only keys.
        diagram = {**session.diagram(), "limits": {"detail_below": erd_scope.DETAIL_BELOW}}
        out = {"diagram": diagram, "changed_files": session.changed_files(),
               "since_files": session.since_files()}
        if diagram.get("problem"):
            out["problem"] = diagram["problem"]
        return out

    def _diagram(self, _):
        self._json(200, self._payload())

    def _table(self, _):
        try:
            ids = parse_qs(urlsplit(self.path).query, strict_parsing=True, keep_blank_values=True).get("id", [])
        except ValueError:
            ids = []
        if len(ids) != 1 or not ids[0] or len(ids[0]) > MAX_ID:
            return self._fail(400, "an id is required")
        try:
            found = self.server.session.table(ids[0])
        except LookupError:
            return self._fail(404, "no such table")
        self._json(200, {"table": found})

    def _scope(self, spec):
        try:
            self.server.session.set_scope(spec)
        except ScopeNeedsConfirmation as error:
            return self._fail(422, str(error), kind="needs_confirmation")
        except ScopeTooLarge as error:
            return self._fail(422, str(error), kind="too_large")
        except ScopeEmpty as error:
            return self._fail(422, str(error), kind="empty")
        except ScopeError as error:
            return self._fail(422, str(error), kind="scope")
        except (ValueError, TypeError):
            return self._fail(400, "the scope is not valid")
        self.server.scoped = True
        self._json(200, self._payload())

    def _edit(self, edit):
        try:
            self.server.session.edit(edit)
        except EditError as error:
            return self._fail(422, str(error))
        except ValueError as error:  # e.g. a character the file system refuses; nothing was left written
            return self._fail(422, f"the edit could not be applied: {str(error)[:200]}")
        except OSError:
            self.server.announce()  # a multi-file edit may have written something before failing
            return self._fail(500, WRITE_FAILED)
        self.server.announce()
        self._json(200, self._payload())

    def _layout_get(self, _):
        self._json(200, {"layout": self.server.session.layout_get()})

    def _layout_put(self, body):
        model, positions = body.get("model"), body.get("positions")
        if not isinstance(model, str):
            return self._fail(422, "model must be a string")
        try:
            self.server.session.layout_put(model, positions)
        except ValueError as error:
            return self._fail(422, str(error))
        except OSError:
            return self._fail(500, WRITE_FAILED)
        self._json(200, {"ok": True})

    def _events(self, _):
        server = self.server
        self.close_connection = True
        seen = server.count()  # before the headers, so no announcement is missed
        self._headers(200, "text/event-stream", None, {"Connection": "close"})
        self.wfile.write(b":\n\n")
        self.wfile.flush()
        idle = 0.0
        while not server.stop.is_set():
            now = server.wait_change(seen, TICK)
            if server.stop.is_set():
                break
            if now != seen:
                seen, idle = now, 0.0
                self.wfile.write(b"event: changed\ndata: {}\n\n")
            else:
                idle += TICK
                if idle >= KEEPALIVE:
                    idle = 0.0
                    self.wfile.write(b":\n\n")
                elif self._peer_closed():
                    break
                else:
                    continue
            self.wfile.flush()

    def _peer_closed(self) -> bool:
        try:
            readable, _, _ = select.select([self.connection], [], [], 0)
            return bool(readable) and self.connection.recv(1, socket.MSG_PEEK) == b""
        except (OSError, ValueError):
            return True


def serve(session: Session, page_factory: Callable[[], str], port: int = 0, open_browser: bool = True,
          on_ready: Callable[[str], None] | None = None, scoped: bool = False,
          on_server: Callable[[ErdServer], None] | None = None) -> int:
    """Serve until Ctrl+C; returns 0. on_ready(url) is called once the port is bound, then
    on_server(server) (tests use it to stop the server), both before serving starts.
    scoped=True: the caller already set the session's scope. A bind failure raises OSError."""
    server = make_server(session, page_factory, port, scoped=scoped)
    url = f"http://{HOST}:{server.server_address[1]}/"
    try:
        if on_ready:
            on_ready(url)
        if on_server:
            on_server(server)
        if open_browser:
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
