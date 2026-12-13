import http.client
import json
import shutil
import socket
import threading
import time

import pytest
from conftest import git

import tools.erd_scope as erd_scope
from tools.erd_server import make_server
from tools.erd_session import Session

MODEL = "models/sqlserver/AdventureWorks2019"
BUILD = f"{MODEL}/dbo.AWBuildVersion.yaml"
BUILD_ID = "sqlserver.aw2019.dbo.aw_build_version"
SHIFT = f"{MODEL}/HumanResources.Shift.yaml"
WHOLE = {"model": MODEL, "whole_model": True, "depth": 1}
PAGE = "<!doctype html><title>erd</title>"
JSON = {"Content-Type": "application/json"}


def column(name):
    return {"name": name, "type": "nvarchar(50)", "nullable": True, "description": "Free text.",
            "logical_name": "", "classification": "internal", "pk": False}


def add(table, name):
    return {"op": "add_column", "table": table, "column": column(name)}


class Client:
    def __init__(self, server):
        self.server = server
        self.port = server.server_address[1]

    def call(self, method, path, body=None, headers=None, raw=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
            sent = dict(JSON if data is not None else {})
            sent.update(headers or {})
            conn.request(method, path, body=data, headers=sent)
            resp = conn.getresponse()
            payload = resp.read()
            return resp, payload
        finally:
            conn.close()

    def json(self, method, path, body=None, **kw):
        resp, payload = self.call(method, path, body, **kw)
        return resp.status, json.loads(payload)


def start(session, page_factory=lambda: PAGE, **kw):
    server = make_server(session, page_factory, port=0, poll_interval=0.05, **kw)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def stop(server, thread):
    server.shutdown()
    server.server_close()
    thread.join(5)
    assert not thread.is_alive()


@pytest.fixture(scope="module")
def shared(tmp_path_factory):
    import subprocess
    root = tmp_path_factory.mktemp("shared") / "repo"
    root.mkdir()
    shutil.copytree("tests/fixtures/models", root / "models")
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "m"]):
        git(root, *args)
    server, thread = start(Session(root))
    yield Client(server)
    stop(server, thread)


@pytest.fixture
def live(repo):
    server, thread = start(Session(repo))
    yield Client(server), repo
    stop(server, thread)


def test_page_is_served_and_models_listed(shared):
    resp, body = shared.call("GET", "/")
    assert resp.status == 200 and body.decode() == PAGE
    assert resp.getheader("Content-Type").startswith("text/html")
    assert resp.getheader("Cache-Control") == "no-store"
    assert resp.getheader("X-Content-Type-Options") == "nosniff"
    assert resp.getheader("Referrer-Policy") == "no-referrer"
    status, data = shared.json("GET", "/api/models")
    assert status == 200 and data["models"][0]["key"] == MODEL


def test_diagram_without_scope_asks_for_one(live):
    client, _ = live
    assert client.json("GET", "/api/diagram") == (200, {"diagram": None, "needs_scope": True})


def test_scope_then_diagram_has_nodes(live):
    client, _ = live
    status, data = client.json("POST", "/api/scope", WHOLE)
    assert status == 200 and data["diagram"]["models"][0]["nodes"]
    status, data = client.json("GET", "/api/diagram")
    assert status == 200 and data["diagram"]["models"][0]["nodes"] and data["changed_files"] == []


def test_edit_updates_diagram_and_marks_added_column(live):
    client, repo = live
    client.json("POST", "/api/scope", WHOLE)
    status, data = client.json("POST", "/api/edit", add(BUILD_ID, "Release Notes"))
    assert status == 200 and data["changed_files"] == [BUILD]
    node = next(t for m in data["diagram"]["models"] for t in m["nodes"] if t["id"] == BUILD_ID)
    assert "Release Notes" in json.dumps(node)
    assert "Release Notes" in (repo / BUILD).read_text(encoding="utf-8")


def test_rejected_edit_returns_422_and_writes_nothing(live):
    client, repo = live
    before = (repo / BUILD).read_bytes()
    status, data = client.json("POST", "/api/edit", add("no.such.table", "X"))
    assert status == 422 and data["error"]
    assert (repo / BUILD).read_bytes() == before


def test_scope_over_limit_is_422_with_kind(live, monkeypatch):
    client, _ = live
    monkeypatch.setattr(erd_scope, "WARN_AT", 10)
    status, data = client.json("POST", "/api/scope", WHOLE)
    assert status == 422 and data["kind"] == "needs_confirmation" and data["error"]
    status, data = client.json("POST", "/api/scope", {**WHOLE, "allow_large": True})
    assert status == 200


def test_scope_empty_is_422_with_kind(live):
    client, _ = live
    status, data = client.json("POST", "/api/scope", {"model": MODEL, "tables": ["*NoSuchTable*"], "depth": 0})
    assert status == 422 and data["kind"] == "empty"


def test_layout_round_trip(live):
    client, _ = live
    assert client.json("GET", "/api/layout") == (200, {"layout": {}})
    status, _ = client.json("PUT", "/api/layout", {"model": MODEL, "positions": {BUILD_ID: [1, 2]}})
    assert status == 200
    assert client.json("GET", "/api/layout")[1] == {"layout": {MODEL: {BUILD_ID: [1, 2]}}}
    assert client.json("PUT", "/api/layout", {"model": MODEL, "positions": [1]})[0] == 422


def test_foreign_host_header_is_403(shared):
    for host in ("evil.example.com", f"evil.example.com:{shared.port}", "127.0.0.1:1", "localhost"):
        resp, body = shared.call("GET", "/api/models", headers={"Host": host})
        assert resp.status == 403, host
    resp, _ = shared.call("GET", "/api/models", headers={"Host": f"localhost:{shared.port}"})
    assert resp.status == 200


def test_foreign_origin_is_403(shared):
    resp, _ = shared.call("POST", "/api/scope", WHOLE, headers={"Origin": "http://evil.example.com"})
    assert resp.status == 403
    resp, _ = shared.call("GET", "/api/models", headers={"Origin": "null"})
    assert resp.status == 403
    resp, _ = shared.call("GET", "/api/models", headers={"Origin": f"http://127.0.0.1:{shared.port}"})
    assert resp.status == 200


def test_text_plain_post_is_415(shared):
    resp, _ = shared.call("POST", "/api/scope", raw=b"{}", headers={"Content-Type": "text/plain"})
    assert resp.status == 415
    resp, _ = shared.call("PUT", "/api/layout", raw=b"{}", headers={"Content-Type": "text/plain"})
    assert resp.status == 415
    resp, _ = shared.call("POST", "/api/edit", raw=b"{}", headers={"Content-Type": "application/json; charset=utf-8"})
    assert resp.status == 422  # accepted type, rejected edit


def test_oversize_body_is_413(shared):
    # the server answers from the header alone, without reading the body
    sock = socket.create_connection(("127.0.0.1", shared.port), timeout=5)
    sock.sendall(f"POST /api/edit HTTP/1.1\r\nHost: 127.0.0.1:{shared.port}\r\n"
                 f"Content-Type: application/json\r\nContent-Length: {1024 * 1024 + 1}\r\n\r\n".encode())
    assert sock.recv(4096).startswith(b"HTTP/1.1 413")
    sock.close()


def test_malformed_json_is_400_and_non_object_too(shared):
    assert shared.call("POST", "/api/edit", raw=b"{nope")[0].status == 400
    assert shared.call("POST", "/api/edit", raw=b"[1]")[0].status == 400
    assert shared.call("POST", "/api/edit", raw=b"\xff\xfe")[0].status == 400


def test_unknown_route_is_404_and_wrong_method_405(shared):
    assert shared.call("GET", "/api/nothing")[0].status == 404
    resp, _ = shared.call("DELETE", "/api/models")
    assert resp.status == 405 and "GET" in resp.getheader("Allow")
    assert shared.call("POST", "/api/models", {})[0].status == 405
    assert shared.call("GET", "/api/scope")[0].status == 405


def test_errors_carry_no_stack_trace_or_paths(live):
    client, repo = live
    resp, body = client.call("POST", "/api/edit", add("no.such.table", "X"))
    assert b"Traceback" not in body and str(repo).encode() not in body


def test_handler_exception_is_500_and_server_keeps_running(repo):
    def broken():
        raise RuntimeError(f"secret {repo}")
    server, thread = start(Session(repo), broken)
    try:
        client = Client(server)
        resp, body = client.call("GET", "/")
        assert resp.status == 500 and json.loads(body) == {"error": "internal error"}
        assert client.json("GET", "/api/models")[0] == 200
    finally:
        stop(server, thread)


def test_hostile_names_never_appear_raw_in_responses(live):
    client, _ = live
    client.json("POST", "/api/scope", WHOLE)
    name = "</script><b>&\u2028\u2029"
    status, _ = client.json("POST", "/api/edit", add(BUILD_ID, name))
    assert status == 200
    resp, body = client.call("GET", "/api/diagram")
    for raw in (b"</script>", b"<", b">", b"&", "\u2028".encode(), "\u2029".encode()):
        assert raw not in body
    assert json.loads(body) and name in json.dumps(json.loads(body), ensure_ascii=False)


def test_binds_to_loopback_only(shared):
    assert shared.server.server_address[0] == "127.0.0.1"


def test_half_saved_file_keeps_serving_last_good_diagram_with_problem(live):
    client, repo = live
    client.json("POST", "/api/scope", WHOLE)
    good = client.json("GET", "/api/diagram")[1]
    (repo / SHIFT).write_text("a: [\n", encoding="utf-8")
    status, bad = client.json("GET", "/api/diagram")
    assert status == 200 and "HumanResources.Shift.yaml" in bad["diagram"]["problem"]
    assert bad["problem"] == bad["diagram"]["problem"]
    assert bad["diagram"]["models"] == good["diagram"]["models"]


class Stream:
    def __init__(self, client):
        self.sock = socket.create_connection(("127.0.0.1", client.port), timeout=5)
        self.sock.sendall(f"GET /api/events HTTP/1.1\r\nHost: 127.0.0.1:{client.port}\r\n\r\n".encode())
        self.buf = b""

    def read_until(self, needle, seconds=5):
        end = time.time() + seconds
        while needle not in self.buf and time.time() < end:
            try:
                chunk = self.sock.recv(4096)
            except socket.timeout:
                continue
            if not chunk:
                break
            self.buf += chunk
        return needle in self.buf

    def close(self):
        self.sock.close()


def test_events_stream_announces_an_outside_edit(live):
    client, repo = live
    stream = Stream(client)
    try:
        assert stream.read_until(b"\r\n\r\n")
        assert b"text/event-stream" in stream.buf and b"no-store" in stream.buf
        (repo / SHIFT).write_bytes((repo / SHIFT).read_bytes() + b"# touched\n")
        assert stream.read_until(b"event: changed\ndata: {}\n\n")
    finally:
        stream.close()


def test_events_stream_announces_own_edit(live):
    client, _ = live
    client.json("POST", "/api/scope", WHOLE)
    stream = Stream(client)
    try:
        assert stream.read_until(b"\r\n\r\n")
        client.json("POST", "/api/edit", add(BUILD_ID, "Release Notes"))
        assert stream.read_until(b"event: changed")
    finally:
        stream.close()


def test_events_stream_sends_keepalive_comment(repo, monkeypatch):
    import tools.erd_server as srv
    monkeypatch.setattr(srv, "KEEPALIVE", 0.2)
    server, thread = start(Session(repo))
    stream = Stream(Client(server))
    try:
        assert stream.read_until(b"\n:\n\n")
    finally:
        stream.close()
        stop(server, thread)


def test_shutdown_ends_open_streams_promptly(repo):
    server, thread = start(Session(repo))
    stream = Stream(Client(server))
    assert stream.read_until(b"\r\n\r\n")
    started = time.time()
    stop(server, thread)
    assert time.time() - started < 3
    assert stream.read_until(b"never", seconds=3) is False  # connection ended (recv returned b"")
    stream.close()


def test_disconnected_streams_do_not_leak_threads(live):
    client, repo = live
    before = threading.active_count()
    for _ in range(5):
        stream = Stream(client)
        assert stream.read_until(b"\r\n\r\n")
        stream.close()
    end = time.time() + 5
    while threading.active_count() > before and time.time() < end:
        time.sleep(0.05)
    assert threading.active_count() <= before
    assert client.json("GET", "/api/models")[0] == 200


def test_slow_client_is_dropped_by_read_timeout(repo):
    server, thread = start(Session(repo), request_timeout=0.3)
    try:
        sock = socket.create_connection(("127.0.0.1", server.server_address[1]), timeout=5)
        sock.sendall(f"POST /api/edit HTTP/1.1\r\nHost: 127.0.0.1:{server.server_address[1]}\r\n"
                     "Content-Type: application/json\r\nContent-Length: 100\r\n\r\n{".encode())
        started = time.time()
        data = b""
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            data += chunk
        assert time.time() - started < 3
        sock.close()
        assert Client(server).json("GET", "/api/models")[0] == 200
    finally:
        stop(server, thread)
