"""Fixtures: a fake service in place of Planka, the settings in a temporary directory, and a
scripted user in place of the launcher's approval menu."""
import asyncio
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from access_broker.broker import Broker  # noqa: E402
from access_broker.server import make_server  # noqa: E402
from access_broker.settings import project_file  # noqa: E402
from mcp.client.client import Client  # noqa: E402

SECRET = "secret-token-1234"


class Service:
    """The fake service: records every request it gets."""

    def __init__(self):
        self.requests = []
        service = self

        class Handler(BaseHTTPRequestHandler):
            def handle_any(self):
                url = urlsplit(self.path)
                length = int(self.headers.get("Content-Length") or 0)
                service.requests.append({
                    "method": self.command, "path": url.path, "query": parse_qs(url.query),
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": self.rfile.read(length).decode()})
                status, headers = 200, {}
                body = json.dumps({"ok": True, "path": url.path})
                if url.path == "/api/redirect":
                    status, headers, body = 302, {"Location": "/api/target"}, ""
                elif url.path == "/api/missing":
                    status, body = 404, json.dumps({"error": "not found"})
                elif url.path.startswith("/api/text/"):
                    body = "x" * int(url.path.rsplit("/", 1)[1])
                data = body.encode()
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = handle_any

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, args=(0.01,), daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def calls(self):
        return [f"{r['method']} {r['path']}" for r in self.requests]


class User:
    """The user at the approval menu: sees each prompt, answers with the keys of the script, in
    order; with the script used up, a prompt stays unanswered until answer() is called."""

    def __init__(self, script=""):
        self.script = list(script)
        self.prompts = []      # each prompt once, as first shown
        self.current = None    # what the menu shows now (None: nothing)
        self.shown = []        # everything shown, in order
        self.broker = None
        self.answered = set()

    def show(self, prompt):
        self.current = prompt
        self.shown.append(prompt)
        if prompt is None:
            return
        if all(p["id"] != prompt["id"] for p in self.prompts):
            self.prompts.append(prompt)
        if self.script and prompt["id"] not in self.answered:
            self.answered.add(prompt["id"])
            asyncio.get_running_loop().call_soon(self.broker.answer, prompt["id"],
                                                 self.script.pop(0))

    def answer(self, key):
        self.answered.add(self.current["id"])
        self.broker.answer(self.current["id"], key)


class Setup:
    """The two settings files, and what starts a session on them."""

    def __init__(self, tmp_path, service):
        self.service = service
        self.global_file = tmp_path / "settings" / "access.json"
        self.global_file.parent.mkdir()
        self.project = tmp_path / "project"
        self.other_project = tmp_path / "other"
        self.project.mkdir()
        self.other_project.mkdir()
        self.files = tmp_path / "files"  # the sandbox's TMPDIR
        self.files.mkdir()
        self.write("global", {"resources": {"planka": self.resource()}})

    def resource(self, url=None, description="The fake task tracker", token=SECRET):
        """A resource's definition, for the fake service unless told otherwise."""
        return {"type": "http", "description": description, "url": url or self.service.url,
                "path_prefix": "/api/",
                **({"auth": {"header": "X-Api-Key", "value": token}} if token is not None else {})}

    def path(self, scope, project=None):
        return (self.global_file if scope == "global"
                else project_file(self.global_file, project or self.project))

    def write(self, scope, data, project=None):
        """Write the settings file of *scope* ("global" or "project"): *data* as JSON, or a
        text as it is."""
        path = self.path(scope, project)
        path.parent.mkdir(exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data))

    def stored(self, scope, project=None):
        return json.loads(self.path(scope, project).read_text())

    def rules(self, rules, scope="global"):
        """Make *rules* ({resource: {pattern: kind}}) the rules section of *scope*'s file."""
        data = self.stored(scope) if self.path(scope).exists() else {}
        self.write(scope, {**data, "rules": rules})

    def session(self, script="", project=None):
        """A new session (a new Claude process) in *project*: (client, user). The client is
        to be entered with "async with"."""
        user = User(script)
        broker = Broker(global_file=self.global_file, directory=project or self.project,
                        files_dir=self.files, on_prompt=user.show)
        user.broker = broker
        return Client(make_server(broker)), user


# The answers' keys of a prompt for a new rule, and of one for a call an ask rule decides on
RULE_KEYS, CALL_KEYS = "pgaxc", "ax"


def field(prompt, label):
    """The text of the prompt's field *label*; a table as its rows, cells joined by " | ",
    rows by "\\n"."""
    (found,) = [f for f in prompt["fields"] if f["label"] == label]
    if "table" in found:
        return "\n".join(" | ".join(row) for row in found["table"])
    return found["text"]


def keys(prompt):
    """The keys of the prompt's answers, in order."""
    return "".join(answer["key"] for row in prompt["answers"] for answer in row)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def service():
    service = Service()
    yield service
    service.close()


@pytest.fixture
def setup(tmp_path, service):
    return Setup(tmp_path, service)


async def request(client, method, path, **more):
    """http_request on the resource planka; the result's fields."""
    args = {"resource": "planka", "method": method, "path": path, "reason": "testing", **more}
    result = await client.call_tool("access_resource", args)
    assert not result.is_error, result.content
    return result.structured_content


def rule_args(pattern):
    """The tool add_resource_rule's methods and path, from *pattern* written as text."""
    methods, _, path = pattern.partition(" ")
    return {"methods": methods.split(","), "path": path}


async def ask_rule(client, pattern, **more):
    """add_resource_rule on the resource planka for *pattern* ("<methods> <path>"); the
    result's fields."""
    args = {"resource": "planka", **rule_args(pattern), "reason": "testing", **more}
    result = await client.call_tool("add_resource_rule", args)
    assert not result.is_error, result.content
    return result.structured_content
