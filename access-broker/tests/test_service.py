"""The broker as the launcher runs it (service), end to end: an MCP client connected as Claude
Code in the sandbox is (socat to the socket), and the launcher's side (read, answer)."""
import asyncio
import json
import socket
from pathlib import Path

import pytest
from mcp.client.client import Client
from mcp.client.stdio import StdioServerParameters

from access_broker.service import Service, StartError
from conftest import RULE_KEYS, SECRET, field, keys, set_rules

pytestmark = pytest.mark.anyio


def start(setup, tmp_path, socket=None):
    return Service(socket or tmp_path / "broker.sock", setup.project, setup.files,
                   setup.global_file)


class Launcher:
    """The launcher's side: starts the broker, reads the prompts, sends the answers."""

    def __init__(self, setup, tmp_path):
        self.socket = tmp_path / "broker.sock"
        self.service = start(setup, tmp_path)
        self.prompts = []  # read, not yet taken
        self.alive = True

    async def prompt(self):
        for _ in range(1000):
            if self.alive and not self.prompts:
                more, self.alive = self.service.read()
                self.prompts += more
            if self.prompts:
                return self.prompts.pop(0)
            await asyncio.sleep(0.01)
        raise AssertionError("no prompt")

    def answer(self, prompt, key, text=None):
        self.service.answer(prompt["id"], key, text)

    def client(self):
        return Client(StdioServerParameters(
            command="socat", args=["STDIO", f"UNIX-CONNECT:{self.socket}"]))


@pytest.fixture
async def launcher(setup, tmp_path):
    launcher = Launcher(setup, tmp_path)
    yield launcher
    launcher.service.stop()


async def call(client, path):
    args = {"resource": "planka", "method": "GET", "path": path, "reason": "testing"}
    return (await client.call_tool("access_resource", args)).structured_content


async def test_request_prompt_answer(setup, service, launcher):
    async with launcher.client() as client:
        task = asyncio.ensure_future(set_rules(client, {"GET /api/cards/*": "allow"}))
        prompt = await launcher.prompt()
        assert field(prompt, "Add") == "allow  GET /api/cards/*" and keys(prompt) == RULE_KEYS
        assert not task.done()
        launcher.answer(prompt, "p")
        assert (await task)["outcome"] == "changed"
        assert await launcher.prompt() is None
        assert (await call(client, "/api/cards/2"))["outcome"] == "done"
        filed = (await client.call_tool("access_resource", {
            "resource": "planka", "method": "GET", "path": "/api/cards/3", "reason": "testing",
            "to_file": True})).structured_content
        assert json.loads(Path(filed["body_file"]).read_text())["path"] == "/api/cards/3"
    assert service.calls() == ["GET /api/cards/2", "GET /api/cards/3"]
    assert [r["path"] for r in setup.stored("project")["resources"]["planka"]["rules"]] == [
        "/api/cards/*"]


async def test_a_secret_typed_reaches_the_broker(setup, service, launcher):
    async with launcher.client() as client:
        task = asyncio.ensure_future(client.call_tool("request_resource_secret",
                                                      {"resource": "planka"}))
        prompt = await launcher.prompt()
        assert prompt["entry"] == "Secret"
        launcher.answer(prompt, "Enter", "typed-secret")
        assert (await task).structured_content["outcome"] == "changed"
    assert setup.stored("global")["resources"]["planka"]["secret"] == "typed-secret" != SECRET


async def test_a_waiting_call_follows_the_settings_files(setup, service, launcher):
    setup.rules({"planka": {"GET /api/**": "ask"}})
    async with launcher.client() as client:
        task = asyncio.ensure_future(call(client, "/api/cards/1"))
        assert field(await launcher.prompt(), "Call") == "GET /api/cards/1"
        setup.rules({"planka": {"GET /api/cards/*": "allow"}}, "project")
        assert await launcher.prompt() is None  # without an answer
        assert (await task)["outcome"] == "done"


async def test_a_disconnected_client_s_request_is_dropped(setup, service, launcher):
    async with launcher.client() as client:
        task = asyncio.ensure_future(set_rules(client, {"GET /api/cards/*": "allow"}))
        assert field(await launcher.prompt(), "Add") == "allow  GET /api/cards/*"
    task.cancel()
    assert await launcher.prompt() is None
    # and the broker serves the next client: the next run of claude
    async with launcher.client() as client:
        assert (await call(client, "/api/cards/1"))["outcome"] == "rule_not_found"


async def test_stop_ends_the_requests_and_removes_socket_and_files(setup, service, launcher):
    setup.rules({"planka": {"GET /api/**": "allow"}})
    async with launcher.client() as client:
        filed = (await client.call_tool("access_resource", {
            "resource": "planka", "method": "GET", "path": "/api/cards/3", "reason": "testing",
            "to_file": True})).structured_content
        assert Path(filed["body_file"]).exists()
        task = asyncio.ensure_future(set_rules(client, {"GET /api/cards/*": "allow"}))
        await launcher.prompt()
        launcher.service.stop()
        assert not launcher.service.thread.is_alive()
        task.cancel()
    assert not launcher.socket.exists() and not Path(filed["body_file"]).exists()
    assert await launcher.prompt() is None and not launcher.alive


async def test_only_its_user_can_connect(setup, service, launcher):
    assert launcher.socket.stat().st_mode & 0o777 == 0o600


async def test_a_broker_that_cannot_start_says_why(setup, service, tmp_path):
    with pytest.raises(StartError, match="longer than"):
        start(setup, tmp_path, tmp_path / ("s" * 120))
    with pytest.raises(StartError, match="socket"):
        start(setup, tmp_path, tmp_path / "missing" / "broker.sock")
    setup.write("project", {"resources": {"planka": setup.resource()}})
    with pytest.raises(StartError, match="planka is defined both in"):
        start(setup, tmp_path)
    setup.write("project", "{not json")
    with pytest.raises(StartError, match=str(setup.path("project"))):
        start(setup, tmp_path)


async def test_an_error_in_the_broker_ends_it_and_says_why(setup, service, launcher):
    async def fails(listener):
        raise OSError(24, "Too many open files")

    launcher.service.loop.sock_accept = fails  # from the next connection on
    with socket.socket(socket.AF_UNIX) as conn:
        conn.connect(str(launcher.socket))
    for _ in range(500):
        if not launcher.service.thread.is_alive():
            break
        await asyncio.sleep(0.01)
    assert await launcher.prompt() is None and not launcher.alive
    assert launcher.service.error
