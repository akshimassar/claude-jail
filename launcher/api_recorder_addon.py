"""The API recorder's mitmproxy addon (loaded by the mitmdump that api_recorder.py runs): it writes
each request with its response to the API dump that was the current one when the request started, in
mitmproxy's own format (read with mitmweb -r or mitmproxy.io.FlowReader), once the response has
ended or was cut off. The option api_recorder_current_dump names the file with the path of the
current API dump; the one api_recorder_running names is made once mitmdump listens.

The Secrets in the headers (MASKED_HEADERS) are masked in what is written: a copy, so they never
reach the disk, while the request goes upstream unchanged. The response is passed on as it arrives.

When something cannot be recorded, mitmdump ends, so that the Launcher notices and no later request
passes unrecorded; the response to the one concerned may have been passed on already."""
import functools
import io
import os
import sys
from pathlib import Path

from mitmproxy import ctx
from mitmproxy.io import FlowWriter

MASKED_HEADERS = ("authorization", "x-api-key")


def ends_on_error(hook):
    """*hook*, where any error ends mitmdump: by itself mitmproxy only logs it and goes on. The error
    is its last output, which the Launcher shows."""
    @functools.wraps(hook)
    def wrapper(self, *args):
        try:
            return hook(self, *args)
        except Exception as e:
            self.record_active()
            print(f"cannot record the API requests: {type(e).__name__}: {e}", file=sys.stderr,
                  flush=True)
            os._exit(1)  # after sys.exit, mitmproxy would print a traceback
    return wrapper


class ApiRecorderAddon:
    def __init__(self):
        # The requests whose response has not ended: flow.id: (flow, its API dump, the response's
        # body so far)
        self.active = {}

    def load(self, loader):
        loader.add_option("api_recorder_current_dump", str, "",
                          "The file with the path of the current API dump")
        loader.add_option("api_recorder_running", str, "", "The file made once mitmdump listens")

    @ends_on_error
    def running(self):
        Path(ctx.options.api_recorder_running).touch()

    @ends_on_error
    def requestheaders(self, flow):
        dump = Path(ctx.options.api_recorder_current_dump).read_text()
        self.active[flow.id] = flow, dump, bytearray()

    @ends_on_error
    def responseheaders(self, flow):
        body = self.active[flow.id][2]

        def pass_on(chunk):
            body.extend(chunk)
            return chunk
        flow.response.stream = pass_on

    @ends_on_error
    def response(self, flow):
        self.record(flow)

    @ends_on_error
    def error(self, flow):
        self.record(flow)

    def done(self):
        self.record_active()

    def record_active(self):
        """Record the requests still in progress, as far as that works."""
        for flow, _, _ in list(self.active.values()):
            try:
                self.record(flow)
            except Exception as e:
                print(f"{flow.request.path}: not recorded: {e}", file=sys.stderr)

    def record(self, flow):
        if flow.id not in self.active:
            return
        _, dump, body = self.active.pop(flow.id)
        copy = flow.copy()
        for name in MASKED_HEADERS:
            if name in copy.request.headers:
                copy.request.headers[name] = "<masked>"
        if copy.response:
            copy.response.raw_content = bytes(body)  # mitmproxy keeps none of a streamed one
        data = io.BytesIO()
        FlowWriter(data).add(copy)
        fd = os.open(dump, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o640)
        with open(fd, "ab") as f:
            f.write(data.getvalue())


addons = [ApiRecorderAddon()]
