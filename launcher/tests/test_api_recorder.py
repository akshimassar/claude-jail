"""Tests of the API recorder: api_recorder.py with the real mitmdump and socat, in front of an API of
the tests' own."""
import contextlib
import http.client
import os
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from mitmproxy.io import FlowReader

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "launcher"))
import api_recorder  # noqa: E402
import api_recorder_addon  # noqa: E402

EVENTS = [b"data: 0\n\n", b"data: 1\n\n", b"data: 2\n\n"]


def wait_for(condition, timeout=15):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if result := condition():
            return result
        time.sleep(0.05)
    pytest.fail("timed out")


@pytest.fixture
def make_server():
    """A function that starts an HTTP server; its received: the (Host, Authorization) of each
    request, its body_received: how many bytes of the current request's body it got so far. It
    answers with EVENTS, each once the test has released it."""
    servers = []

    def make():
        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self):
                server.body_received = 0
                length = int(self.headers["content-length"])
                while server.body_received < length:
                    server.body_received += len(
                        self.rfile.read1(length - server.body_received))
                server.received.append((self.headers["host"], self.headers["authorization"]))
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.send_header("transfer-encoding", "chunked")
                self.end_headers()
                for event in EVENTS:
                    server.release.acquire(timeout=10)
                    self.wfile.write(b"%x\r\n%s\r\n" % (len(event), event))
                self.wfile.write(b"0\r\n\r\n")

            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.received, server.release = [], threading.Semaphore(0)
        server.body_received = 0
        server.address = f"127.0.0.1:{server.server_port}"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return server
    yield make
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.fixture
def api(make_server):
    return make_server()


@pytest.fixture
def recorder(tmp_path, api):
    r = api_recorder.ApiRecorder(
        "ai-test", tmp_path / "dumps", tmp_path / "state", tmp_path / "api.sock",
        log=lambda text: None, upstream=f"http://{api.address}")
    yield r
    r.stop()


def post(recorder, path="/v1/messages"):
    """The response to a request sent to *recorder*'s socket"""
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(15)
    s.connect(str(recorder.socket_path))
    connection = http.client.HTTPConnection("sandbox")
    connection.sock = s
    connection.request("POST", path, b"{}", {"Authorization": "Bearer SECRET"})
    return connection.getresponse()


def dumps(recorder):
    """The flows of each API dump, in the order of their names"""
    result = []
    for path in sorted(recorder.dump_dir.iterdir()):
        with path.open("rb") as f:
            result.append(list(FlowReader(f).stream()))
    return result


def only_flow(recorder):
    wait_for(lambda: dumps(recorder))
    (flow,), = dumps(recorder)
    return flow


def test_recorded_whole_and_passed_on_live(recorder, api):
    recorder.start()
    response = post(recorder)
    for event in EVENTS:  # each arrives before the API sends the next
        api.release.release()
        assert response.readline() + response.readline() == event
    response.read()
    flow = only_flow(recorder)
    assert flow.request.content == b"{}"
    assert flow.response.content == b"".join(EVENTS)


@pytest.mark.parametrize("size", [api_recorder_addon.STREAM_REQUEST_OVER,
                                  api_recorder_addon.STREAM_REQUEST_OVER + 1])
def test_request_body_passed_on_live_only_over_the_limit(recorder, api, size):
    recorder.start()
    body = bytes(range(256)) * (size // 256) + b"x" * (size % 256)
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(15)
    s.connect(str(recorder.socket_path))
    s.sendall(b"POST /v1/messages HTTP/1.1\r\nHost: sandbox\r\n"
              b"Content-Length: %d\r\n\r\n%s" % (size, body[:-1]))
    if size > api_recorder_addon.STREAM_REQUEST_OVER:
        wait_for(lambda: api.body_received == size - 1)
    else:
        time.sleep(1)
        assert api.body_received == 0
    s.sendall(body[-1:])
    api.release.release(3)
    flow = only_flow(recorder)
    s.close()
    assert flow.request.content == body
    assert flow.response.content == b"".join(EVENTS)


def test_secret_masked_in_the_dump_only(recorder, api, tmp_path):
    recorder.start()
    api.release.release(3)
    post(recorder).read()
    assert only_flow(recorder).request.headers["authorization"] == "<masked>"
    assert api.received == [(api.address, "Bearer SECRET")]
    assert not any(b"SECRET" in p.read_bytes() for p in tmp_path.rglob("*") if p.is_file())


@pytest.mark.parametrize("cut_off", ["by the client", "by mitmdump's end"])
def test_response_cut_off_is_recorded_so_far(recorder, api, cut_off):
    recorder.start()
    response = post(recorder)
    api.release.release()
    response.readline()
    if cut_off == "by the client":
        response.close()
    else:
        recorder.mitmdump.stop()
    flow = only_flow(recorder)
    assert flow.response.content == EVENTS[0]
    assert flow.request.headers["authorization"] == "<masked>"


def test_new_dump(recorder, api):
    recorder.start()
    response = post(recorder)  # it stays in the API dump it started in
    recorder.new_dump()
    api.release.release(9)
    post(recorder).read()
    response.read()
    recorder.new_dump()
    post(recorder).read()
    wait_for(lambda: [len(flows) for flows in dumps(recorder)] == [1, 1, 1])


def test_no_way_to_another_host(recorder, api, make_server):
    recorder.start()
    other = make_server()
    for server in (api, other):
        server.release.release(6)
    post(recorder, path=f"http://{other.address}/v1/messages").read()
    assert len(api.received) == 1 and other.received == []


def test_modes(recorder, api):
    recorder.start()
    api.release.release(3)
    post(recorder).read()
    only_flow(recorder)
    dump, = recorder.dump_dir.iterdir()
    assert recorder.dump_dir.stat().st_mode & 0o777 == 0o750
    assert dump.stat().st_mode & 0o007 == 0
    assert recorder.socket_path.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("name", ["mitmdump", "socat"])
def test_how_it_ended(recorder, name):
    recorder.start()
    assert recorder.how_it_ended() is None
    getattr(recorder, name).process.kill()
    assert wait_for(recorder.how_it_ended).startswith(f"{name} ended with code -9")


def test_mitmdump_ends_when_it_cannot_record(recorder, api):
    recorder.start()
    recorder.dump_dir.rmdir()
    api.release.release(3)
    with contextlib.suppress(http.client.IncompleteRead):
        post(recorder).read()
    reason = wait_for(recorder.how_it_ended)
    assert "cannot record the API requests: FileNotFoundError" in reason


def current_dump_file(recorder):
    path, = recorder.state_dir.glob("*.current-dump")
    return path


def test_mitmdump_ends_on_any_error_in_the_addon(recorder, api):
    recorder.start()
    current_dump_file(recorder).write_bytes(b"\xff")  # no file error: not UTF-8
    with contextlib.suppress(ConnectionError, http.client.HTTPException):
        post(recorder)
    assert "cannot record the API requests: UnicodeDecodeError" in wait_for(recorder.how_it_ended)
    assert api.received == []


def test_requests_in_progress_are_recorded_when_another_cannot_be(recorder, api):
    recorder.start()
    response = post(recorder)
    api.release.release()
    response.readline()
    current_dump_file(recorder).unlink()
    with contextlib.suppress(ConnectionError, http.client.HTTPException):
        post(recorder)
    wait_for(recorder.how_it_ended)
    assert only_flow(recorder).response.content == EVENTS[0]


def test_an_install_does_not_change_the_running_addon(recorder, api, monkeypatch, tmp_path):
    addon = tmp_path / "addon.py"
    addon.write_text(api_recorder.ADDON.read_text())
    monkeypatch.setattr(api_recorder, "ADDON", addon)
    recorder.start()
    addon.write_text("not Python")
    time.sleep(2)  # mitmdump looks at the file every second
    api.release.release(3)
    post(recorder).read()
    assert only_flow(recorder).response.content == b"".join(EVENTS)


@pytest.mark.parametrize("name", ["a,b", "a'b", "a(b", "a!!b", 'a"b', "a b", "a[b", "a\\b", "a:b"])
def test_socket_in_a_directory_named(api, tmp_path, name):
    (tmp_path / name).mkdir()
    r = api_recorder.ApiRecorder(
        "ai-test", tmp_path / "dumps", tmp_path / "state", tmp_path / name / "api.sock",
        log=lambda text: None, upstream=f"http://{api.address}")
    try:
        r.start()
        api.release.release(3)
        assert post(r).read() == b"".join(EVENTS)
    finally:
        r.stop()


def test_no_new_dump(recorder):
    recorder.start()
    recorder.state_dir.rename(recorder.state_dir.with_name("moved"))
    with pytest.raises(api_recorder.RecordingError, match="no new API dump: .*No such file"):
        recorder.new_dump()


# --- It cannot start --------------------------------------------------------------------------

def test_missing_programs(recorder, monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(api_recorder.RecordingError, match="not installed: mitmdump, socat, setpriv"):
        recorder.start()


def test_socket_path_too_long(recorder, tmp_path):
    recorder.socket_path = tmp_path / ("s" * 108)
    with pytest.raises(api_recorder.RecordingError, match="longer than"):
        recorder.start()


def test_dump_dir_cannot_be_made(recorder, tmp_path):
    (tmp_path / "dumps").write_text("a file")
    with pytest.raises(api_recorder.RecordingError, match="File exists"):
        recorder.start()


def test_mitmdump_does_not_come_up(recorder, monkeypatch, tmp_path):
    (tmp_path / "bin").mkdir()
    program = tmp_path / "bin" / "mitmdump"
    program.write_text("#!/bin/sh\necho it is broken; exit 1\n")
    program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{program.parent}:{os.environ['PATH']}")
    with pytest.raises(api_recorder.RecordingError, match="mitmdump ended with code 1: it is broken"):
        recorder.start()
    assert not recorder.socket_path.exists()


def test_port_taken_by_another_program(recorder):
    with socket.socket() as other:
        other.bind(("127.0.0.1", recorder.port))
        other.listen()
        with pytest.raises(api_recorder.RecordingError, match="mitmdump ended with code 1"):
            recorder.start()


# --- Old API dumps ----------------------------------------------------------------------------

def test_old_dumps_removed(tmp_path):
    old, recent, other = (tmp_path / name for name in ("old.flows", "recent.flows", "old.txt"))
    for path, days in ((old, 8), (recent, 6), (other, 8)):
        path.touch()
        os.utime(path, (time.time() - days * 86400,) * 2)
    api_recorder.remove_old_dumps(tmp_path, 7, print)
    assert sorted(tmp_path.iterdir()) == sorted([recent, other])


def test_no_dump_dir_to_remove_from(tmp_path):
    api_recorder.remove_old_dumps(tmp_path / "missing", 7, print)
