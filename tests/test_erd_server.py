import http.client
import json
import shutil
import socket
import threading
import time

import pytest
from tests.gitutil import git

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


def start(session, page_factory=lambda: PAGE, poll_interval=0.05, **kw):
    server = make_server(session, page_factory, port=0, poll_interval=poll_interval, **kw)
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


def test_payload_has_since_files(live):
    client, _ = live
    client.json("POST", "/api/scope", WHOLE)
    status, data = client.json("GET", "/api/diagram")
    assert status == 200 and isinstance(data["since_files"], list) and data["since_files"] == []


def test_diagram_carries_the_detail_limit(live):
    client, _ = live
    _, scoped = client.json("POST", "/api/scope", WHOLE)
    status, data = client.json("GET", "/api/diagram")
    assert status == 200
    assert data["diagram"]["limits"] == {"detail_below": erd_scope.DETAIL_BELOW}
    assert scoped["diagram"]["limits"]["detail_below"] == erd_scope.DETAIL_BELOW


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
        self.eof = False

    def read_until(self, needle, seconds=5, count=1):
        end = time.time() + seconds
        while self.buf.count(needle) < count and not self.eof and time.time() < end:
            try:
                chunk = self.sock.recv(4096)
            except socket.timeout:
                continue
            if not chunk:
                self.eof = True
                break
            self.buf += chunk
        return self.buf.count(needle) >= count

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


def test_events_stream_announces_own_edit(repo):
    server, thread = start(Session(repo), poll_interval=60)  # the poller cannot be the source
    try:
        _own_edit_announced(Client(server))
    finally:
        stop(server, thread)


def _own_edit_announced(client):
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
        assert stream.read_until(b"\r\n\r\n")
        assert stream.read_until(b":\n\n", count=2)  # the initial comment and a keep-alive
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
    stream.read_until(b"never", seconds=3)
    assert stream.eof  # recv returned b"": the server ended the stream
    stream.close()


def test_disconnected_streams_do_not_leak_threads(live):
    client, repo = live
    before = set(threading.enumerate())
    for _ in range(5):
        stream = Stream(client)
        assert stream.read_until(b"\r\n\r\n")
        stream.close()
    end = time.time() + 5
    while time.time() < end:
        started = [t for t in threading.enumerate() if t not in before and t.is_alive()]
        if not started:
            break
        time.sleep(0.05)
    assert not started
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


class Broken(Session):
    def edit(self, edit):
        raise PermissionError(13, "locked", "C:/secret/path.yaml")

    def layout_put(self, model, positions):
        raise PermissionError(13, "locked", "C:/secret/layout.json")


def test_io_errors_from_the_session_are_500_without_paths_and_server_keeps_serving(repo):
    server, thread = start(Session(repo))
    server.session = Broken(repo)
    try:
        client = Client(server)
        for method, path, body in (("POST", "/api/edit", add(BUILD_ID, "X")),
                                   ("PUT", "/api/layout", {"model": MODEL, "positions": {}})):
            resp, payload = client.call(method, path, body)
            assert resp.status == 500
            assert json.loads(payload) == {"error": "the file could not be written; is it open in another program?"}
            assert b"secret" not in payload
        assert client.json("GET", "/api/models")[0] == 200
    finally:
        stop(server, thread)


def test_clickjacking_headers_on_every_response(shared):
    for path in ("/", "/api/models", "/api/nothing"):
        resp, _ = shared.call("GET", path)
        assert resp.getheader("X-Frame-Options") == "DENY"
        assert resp.getheader("Content-Security-Policy") == "frame-ancestors 'none'"
        assert resp.getheader("Cross-Origin-Opener-Policy") == "same-origin"


def test_add_table_with_a_nul_in_the_name_is_a_plain_422_and_writes_nothing(live):
    client, repo = live
    before = git(repo, "status", "--porcelain")
    edit = {"op": "add_table", "model": MODEL, "schema": "HumanResources", "name": "a\x00b", "kind": "table",
            "description": "d", "owner": "o", "columns": [column("ID")], "primary": [], "area": "HumanResources"}
    status, payload = client.json("POST", "/api/edit", edit)
    assert status == 422 and "cannot be used in a file name" in payload["error"]
    assert git(repo, "status", "--porcelain") == before == ""


class Invalid(Session):
    def edit(self, edit):
        raise ValueError("embedded null byte")


def test_a_value_error_from_an_edit_is_422_not_500(repo):
    server, thread = start(Session(repo))
    server.session = Invalid(repo)
    try:
        status, payload = Client(server).json("POST", "/api/edit", add(BUILD_ID, "X"))
        assert status == 422 and payload["error"] == "the edit could not be applied: embedded null byte"
    finally:
        stop(server, thread)


def test_refused_requests_with_a_body_always_get_their_answer(shared):
    body = b"{" + b" " * 2048 + b"}"
    for _ in range(50):
        resp, _ = shared.call("POST", "/api/table?id=x", raw=body)
        assert resp.status == 405


def test_layout_put_for_an_unknown_model_or_infinite_point_is_refused(live):
    client, _ = live
    status, payload = client.json("PUT", "/api/layout", {"model": "models/nope/nope", "positions": {}})
    assert status == 422
    resp, payload = client.call("PUT", "/api/layout", raw=b'{"model": "' + MODEL.encode()
                                + b'", "positions": {"' + BUILD_ID.encode() + b'": [1e999, 0]}}')
    assert resp.status == 200
    status, payload = client.json("GET", "/api/layout")
    assert status == 200 and payload == {"layout": {}}


def test_cross_site_fetch_is_403_but_same_origin_is_fine(shared):
    assert shared.call("GET", "/api/models", headers={"Sec-Fetch-Site": "cross-site"})[0].status == 403
    for value in ("same-origin", "same-site", "none"):
        assert shared.call("GET", "/api/models", headers={"Sec-Fetch-Site": value})[0].status == 200


def _raw(client, request):
    sock = socket.create_connection(("127.0.0.1", client.port), timeout=5)
    sock.sendall(request)
    data = sock.recv(4096)
    sock.close()
    return data


def test_huge_content_length_is_413(shared):
    data = _raw(shared, f"POST /api/edit HTTP/1.1\r\nHost: 127.0.0.1:{shared.port}\r\n"
                        f"Content-Type: application/json\r\nContent-Length: {'9' * 400}\r\n\r\n".encode())
    assert data.startswith(b"HTTP/1.1 413")


def test_duplicate_host_headers_are_403(shared):
    host = f"Host: 127.0.0.1:{shared.port}\r\n"
    assert _raw(shared, f"GET /api/models HTTP/1.1\r\n{host}{host}\r\n".encode()).startswith(b"HTTP/1.1 403")


def test_nan_and_infinity_in_a_body_are_400(shared):
    for raw in (b'{"model": "m", "positions": {"a": [NaN, 1]}}', b'{"x": Infinity}', b'{"x": -Infinity}'):
        assert shared.call("PUT", "/api/layout", raw=raw)[0].status == 400


NAV = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"}


def test_cross_site_top_level_navigation_to_the_page_is_allowed(shared):
    resp, body = shared.call("GET", "/", headers=NAV)
    assert resp.status == 200 and body.decode() == PAGE
    assert resp.getheader("X-Frame-Options") == "DENY"


def test_other_cross_site_requests_are_403(shared):
    assert shared.call("GET", "/", headers={**NAV, "Sec-Fetch-Dest": "iframe"})[0].status == 403
    for dest in ("frame", "embed", "object", "image", "script", "empty"):
        assert shared.call("GET", "/", headers={**NAV, "Sec-Fetch-Dest": dest})[0].status == 403, dest
    for mode in ("cors", "no-cors", "same-origin", "websocket"):
        assert shared.call("GET", "/", headers={**NAV, "Sec-Fetch-Mode": mode})[0].status == 403, mode
    for path in ("/api/diagram", "/api/events", "/api/table", "/api/models", "/other"):
        assert shared.call("GET", path, headers=NAV)[0].status == 403, path
    assert shared.call("POST", "/api/edit", {}, headers={"Sec-Fetch-Site": "cross-site"})[0].status == 403
    assert shared.call("POST", "/", {}, headers=NAV)[0].status == 403
    resp, _ = shared.call("GET", "/", headers={**NAV, "Origin": "http://evil.example.com"})
    assert resp.status == 403


def test_same_site_and_missing_fetch_headers_behave_as_before(shared):
    for value in ("same-origin", "same-site", "none"):
        assert shared.call("GET", "/", headers={"Sec-Fetch-Site": value})[0].status == 200
    assert shared.call("GET", "/")[0].status == 200


def test_non_ascii_digit_content_length_is_411(shared):
    data = _raw(shared, f"POST /api/edit HTTP/1.1\r\nHost: 127.0.0.1:{shared.port}\r\n"
                        "Content-Type: application/json\r\nContent-Length: ²\r\n\r\n".encode("latin-1"))
    assert data.startswith(b"HTTP/1.1 411")


def test_serve_announces_url_then_serves_scoped_and_closes(repo, monkeypatch):
    from tools.erd_server import serve
    session = Session(repo)
    session.set_scope(WHOLE)
    events, box = [], {}
    monkeypatch.setattr("webbrowser.open", lambda url: events.append("browser"))

    def ready(url):
        events.append(("ready", url))

    def on_server(server):
        events.append("server")
        box["server"] = server

    result = {}
    thread = threading.Thread(target=lambda: result.update(code=serve(
        session, lambda: PAGE, 0, open_browser=True, on_ready=ready, scoped=True, on_server=on_server)), daemon=True)
    thread.start()
    deadline = time.time() + 10
    while "server" not in box and time.time() < deadline:
        time.sleep(0.01)
    server = box["server"]
    status, data = Client(server).json("GET", "/api/diagram")  # answered, so serve_forever is running
    assert status == 200 and "needs_scope" not in data
    server.shutdown()
    thread.join(10)
    assert not thread.is_alive() and result["code"] == 0
    port = server.server_address[1]
    assert events == [("ready", f"http://127.0.0.1:{port}/"), "server", "browser"]
    assert server.fileno() == -1  # the socket was closed
    assert not server._poller.is_alive()


def test_serve_returns_0_on_ctrl_c_and_closes(repo, monkeypatch):
    from tools.erd_server import ErdServer, serve
    seen = []

    def interrupted(self, poll_interval=0.5):
        seen.append(self)
        raise KeyboardInterrupt

    monkeypatch.setattr(ErdServer, "serve_forever", interrupted)
    assert serve(Session(repo), lambda: PAGE, 0, open_browser=False) == 0
    assert seen[0].fileno() == -1 and seen[0].stop.is_set()


def test_make_server_scoped_skips_the_start_screen(repo):
    session = Session(repo)
    session.set_scope(WHOLE)
    server, thread = start(session, scoped=True)
    try:
        status, data = Client(server).json("GET", "/api/diagram")
        assert status == 200 and "needs_scope" not in data and data["diagram"]["models"]
    finally:
        stop(server, thread)


def test_get_table_returns_the_table(live):
    client, _ = live
    status, data = client.json("GET", f"/api/table?id={BUILD_ID}")
    assert status == 200 and data["table"]["id"] == BUILD_ID and data["table"]["kind"] == "table"
    assert data["table"]["data"]["attributes"][0]["physical"]["name"] == "SystemInformationID"


def test_get_table_404_for_unknown_id(live):
    client, _ = live
    assert client.json("GET", "/api/table?id=no.such") == (404, {"error": "no such table"})


def test_get_table_400_for_missing_empty_repeated_or_long_id(live):
    client, _ = live
    for query in ("", "?id=", f"?id={BUILD_ID}&id={BUILD_ID}", "?id=" + "a" * 301, "?other=1"):
        assert client.json("GET", "/api/table" + query) == (400, {"error": "an id is required"})


def test_get_table_is_get_only_and_host_checked(live):
    client, _ = live
    assert client.call("POST", f"/api/table?id={BUILD_ID}", {})[0].status == 405
    assert client.call("GET", f"/api/table?id={BUILD_ID}", headers={"Host": "evil.example"})[0].status == 403


def test_get_table_escapes_hostile_text(live):
    client, repo = live
    path = repo / BUILD
    text = path.read_bytes().decode("utf-8")
    old = json.loads(client.call("GET", f"/api/table?id={BUILD_ID}")[1])["table"]["data"]["description"]
    path.write_bytes(text.replace(old, "</script><b>&", 1).encode("utf-8"))
    resp, body = client.call("GET", f"/api/table?id={BUILD_ID}")
    assert resp.status == 200 and b"</script>" not in body and b"<" not in body
    assert json.loads(body)["table"]["data"]["description"] == "</script><b>&"


def test_get_table_with_nonconforming_yaml_is_200_valid_json(live):
    client, repo = live
    (repo / "models/sqlserver/AdventureWorks2019/dbo.Odd.yaml").write_text(
        "id: odd.table\nd: 2020-01-01\nb: !!binary aGk=\nn: .nan\n2021-02-03: x\n", encoding="utf-8")
    resp, body = client.call("GET", "/api/table?id=odd.table")
    assert resp.status == 200
    data = json.loads(body, parse_constant=lambda c: pytest.fail(c))["table"]["data"]
    assert data["d"] == "2020-01-01" and data["n"] is None and data["2021-02-03"] == "x"


def test_get_table_bare_id_is_400_and_list_file_is_404(live):
    client, repo = live
    assert client.json("GET", "/api/table?id") == (400, {"error": "an id is required"})
    (repo / "models/sqlserver/AdventureWorks2019/dbo.List.yaml").write_text("- id: x\n", encoding="utf-8")
    assert client.json("GET", "/api/table?id=x") == (404, {"error": "no such table"})


def test_get_table_with_self_referencing_yaml_is_200_valid_json(live):
    client, repo = live
    (repo / "models/sqlserver/AdventureWorks2019/dbo.Cyc.yaml").write_text(
        "id: cyc.table\na: &a {b: *a}\nl: &l [*l]\n", encoding="utf-8")
    resp, body = client.call("GET", "/api/table?id=cyc.table")
    assert resp.status == 200
    data = json.loads(body, parse_constant=lambda c: pytest.fail(c))["table"]["data"]
    assert data["a"] == {"b": None} and data["l"] == [None]
