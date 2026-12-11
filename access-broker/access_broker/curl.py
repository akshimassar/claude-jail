"""One HTTP call to a resource, made with curl. The resource's secret reaches curl through a
pipe, in a header to add: not on its command line, which other processes can read."""
import json
import os
import subprocess
from dataclasses import dataclass
from urllib.parse import urlencode

import anyio

from .rules import Call
from .settings import Resource

# How long the service has to answer
TIMEOUT = 30
# curl's exit codes that say why no response came: (reason, message)
EXIT_CODES = {6: ("unreachable", "the host name could not be resolved"),
              7: ("unreachable", "could not connect to the service"),
              28: ("timeout", f"the service did not answer within {TIMEOUT} seconds"),
              52: ("no_response", "the service sent no response"),
              56: ("no_response", "the connection broke")}


class CallFailed(Exception):
    """No response came. *reason*: "unreachable", "timeout" or "no_response" (the service
    failed), or "curl_not_run" (the broker did); the message says more, without anything
    from curl's own output."""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True)
class Response:
    status: int
    body: bytes


def _query_string(query: dict) -> str:
    """*query* as a query string: a list gives the name once per value, a truth value is
    true or false."""
    def text(value):
        return json.dumps(value) if isinstance(value, bool) else str(value)
    return urlencode([(name, text(v)) for name, value in query.items()
                      for v in (value if isinstance(value, list) else [value])])


async def perform(resource: Resource, call: Call, query: dict | None, body) -> Response:
    """Make *call* on *resource*, with *query* as the query string and *body* (None: none) as
    the JSON body. Redirects are not followed. CallFailed when no response came."""
    url = resource.url + call.path + (f"?{_query_string(query)}" if query else "")
    # -q: no ~/.curlrc. The response's status follows its body, on a line of its own.
    cmd = ["curl", "-q", "--silent", "--globoff", "--proto", "=http,https",
           "--max-time", str(TIMEOUT), "--max-redirs", "0", "--request", call.method,
           "--output", "-", "--write-out", "\n%{http_code}"]
    data = None
    if body is not None:
        cmd += ["--header", "Content-Type: application/json", "--data-binary", "@-"]
        data = json.dumps(body, ensure_ascii=False).encode()
    header_r = None
    try:
        header = resource.header()
        if header:
            header_r, header_w = os.pipe()
            with open(header_w, "wb") as pipe:  # a line: far less than a pipe holds
                pipe.write(f"{header[0]}: {header[1]}\n".encode())
            cmd += ["--header", f"@/dev/fd/{header_r}"]
        done = await anyio.run_process([*cmd, "--", url], input=data, check=False,
                                       stderr=subprocess.DEVNULL,
                                       pass_fds=[header_r] if header_r is not None else [])
    except OSError as e:
        raise CallFailed("curl_not_run", f"curl could not be run: {e.strerror}") from None
    finally:
        if header_r is not None:
            os.close(header_r)
    if done.returncode != 0:
        raise CallFailed(*EXIT_CODES.get(
            done.returncode, ("no_response", f"curl failed with exit code {done.returncode}")))
    out, _, status = done.stdout.rpartition(b"\n")
    return Response(int(status), out)
