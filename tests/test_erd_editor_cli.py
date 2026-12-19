import http.client
import json
import socket
import threading

import pytest

import tools.erd_editor as erd_editor

MODEL = "models/sqlserver/AdventureWorks2019"


def run(argv, monkeypatch, repo):
    """Start main(argv) in a thread; returns (box, thread). box["server"] is the server (via on_server)."""
    monkeypatch.setenv("DMC_MODELS_ROOT", str(repo))
    box = {}
    ready = threading.Event()

    def hook(server):
        box["server"] = server
        ready.set()

    def target():
        box["code"] = erd_editor.main(argv, on_server=hook)
        ready.set()

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    assert ready.wait(10)
    return box, thread


def get(server, path):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


def finish(box, thread):
    box["server"].shutdown()
    thread.join(10)
    assert not thread.is_alive()
    assert box["code"] == 0


def test_prints_the_url_line_and_serves(repo, monkeypatch, capsys):
    box, thread = run(["--port", "0", "--no-browser"], monkeypatch, repo)
    status, body = get(box["server"], "/")
    assert status == 200 and body.startswith(b"<!DOCTYPE html>")
    status, body = get(box["server"], "/api/diagram")
    assert json.loads(body) == {"diagram": None, "needs_scope": True}
    finish(box, thread)
    port = box["server"].server_address[1]
    assert capsys.readouterr().out == f"ERD editor: http://127.0.0.1:{port}/\n"


def test_bad_model_exits_2_with_message(repo, monkeypatch, capsys):
    monkeypatch.setenv("DMC_MODELS_ROOT", str(repo))
    assert erd_editor.main(["--model", "models/nope/none", "--no-browser"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("erd_editor: ")
    assert "Traceback" not in captured.err


def test_scope_flags_preselect(repo, monkeypatch):
    box, thread = run(["--model", MODEL, "--no-browser"], monkeypatch, repo)
    status, body = get(box["server"], "/api/diagram")
    payload = json.loads(body)
    assert status == 200 and "needs_scope" not in payload and payload["diagram"]["models"]
    finish(box, thread)


def test_over_limit_scope_without_allow_large_exits_2(repo, monkeypatch, capsys):
    import tools.erd_scope as erd_scope
    monkeypatch.setenv("DMC_MODELS_ROOT", str(repo))
    monkeypatch.setattr(erd_scope, "WARN_AT", 1)
    assert erd_editor.main(["--model", MODEL, "--no-browser"]) == 2
    assert capsys.readouterr().err.startswith("erd_editor: ")


def test_unknown_since_ref_exits_2_with_the_message(repo, monkeypatch, capsys):
    monkeypatch.setenv("DMC_MODELS_ROOT", str(repo))
    assert erd_editor.main(["--since", "no-such-ref", "--no-browser"]) == 2
    assert capsys.readouterr().err.strip().endswith("erd_editor: unknown ref: no-such-ref")


def test_missing_models_folder_exits_2(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DMC_MODELS_ROOT", str(tmp_path / "absent"))
    assert erd_editor.main(["--no-browser"]) == 2
    assert capsys.readouterr().err.startswith("erd_editor: ")


def test_no_models_exits_2(tmp_path, monkeypatch, capsys):
    (tmp_path / "models").mkdir()
    monkeypatch.setenv("DMC_MODELS_ROOT", str(tmp_path))
    assert erd_editor.main(["--no-browser"]) == 2
    assert capsys.readouterr().err.startswith("erd_editor: ")


@pytest.mark.parametrize("port", ["-1", "65536"])
def test_port_out_of_range_exits_2(port, repo, monkeypatch, capsys):
    monkeypatch.setenv("DMC_MODELS_ROOT", str(repo))
    assert erd_editor.main(["--port", port, "--no-browser"]) == 2
    assert capsys.readouterr().err.startswith("erd_editor: ")


def test_port_in_use_exits_2(repo, monkeypatch, capsys):
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 0))
    blocker.listen()
    try:
        monkeypatch.setenv("DMC_MODELS_ROOT", str(repo))
        code = erd_editor.main(["--port", str(blocker.getsockname()[1]), "--no-browser"])
    finally:
        blocker.close()
    err = capsys.readouterr().err
    assert code == 2 and err.startswith("erd_editor: ") and "Traceback" not in err


def test_browser_opens_unless_suppressed(repo, monkeypatch):
    opened = []
    monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url))
    box, thread = run(["--port", "0"], monkeypatch, repo)
    finish(box, thread)
    assert opened == [f"http://127.0.0.1:{box['server'].server_address[1]}/"]


def test_base_and_pin_warning(repo, monkeypatch, capsys):
    monkeypatch.setattr(erd_editor, "pin_warning", lambda models: "pin is off")
    box, thread = run(["--base", "main", "--no-browser"], monkeypatch, repo)
    finish(box, thread)
    assert capsys.readouterr().err == "pin is off\n"
