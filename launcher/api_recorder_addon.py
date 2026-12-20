"""The API recorder's mitmproxy addon (loaded by the mitmdump that api_recorder.py runs): it writes
each request with its response to the API dump that was the current one when the request started, in
mitmproxy's own format (read with mitmweb -r or mitmproxy.io.FlowReader), once the response has
ended or was cut off. The option api_recorder_current_dump names the file with the path of the
current API dump; the one api_recorder_running names is made once mitmdump listens.

The Secrets in the headers (MASKED_HEADERS) are masked in what is written: a copy, so they never
reach the disk, while the request goes upstream unchanged. The response is passed on as it arrives;
so is a request body larger than STREAM_REQUEST_OVER bytes, or of a length not given.

A record is written by a thread of its own (the writer), in the order the responses ended, so that
mitmdump's event loop, which passes on every request and response, doesn't wait for the disk or the
serialization.

When something cannot be recorded, mitmdump ends, so that the Launcher notices and no later request
passes unrecorded; the response to the one concerned, and to others that ended in the meantime, may
have been passed on already."""
import asyncio
import functools
import io
import os
import queue
import sys
import threading
from pathlib import Path

from mitmproxy import ctx
from mitmproxy.io import FlowWriter

MASKED_HEADERS = ("authorization", "x-api-key")
# Bodies up to this size are passed on whole, larger ones as they arrive
STREAM_REQUEST_OVER = 4096


def ends_on_error(hook):
    """*hook*, where any error ends mitmdump: by itself mitmproxy only logs it and goes on."""
    @functools.wraps(hook)
    def wrapper(self, *args):
        try:
            return hook(self, *args)
        except Exception as e:
            self.end(e)
    return wrapper


def collector(body):
    """A stream function for mitmproxy that passes each chunk on and keeps it in *body*."""
    def pass_on(chunk):
        body.extend(chunk)
        return chunk
    return pass_on


def write(flow, dump):
    """Append *flow* to the API dump *dump*, with MASKED_HEADERS masked."""
    for name in MASKED_HEADERS:
        if name in flow.request.headers:
            flow.request.headers[name] = "<masked>"
    data = io.BytesIO()
    FlowWriter(data).add(flow)
    fd = os.open(dump, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o640)
    with open(fd, "ab") as f:
        f.write(data.getvalue())


class ApiRecorderAddon:
    def __init__(self):
        # The requests whose response has not ended: flow.id: (flow, its API dump, the streamed
        # request body so far or None, the response body so far)
        self.active = {}
        # What the writer is to write: (flow, API dump), and None at the end
        self.to_write = queue.SimpleQueue()
        self.writer = threading.Thread(target=self.write_queued, name="writer", daemon=True)
        self.writer.start()
        self.write_failed = False  # by the writer only
        self.loop = None

    def load(self, loader):
        loader.add_option("api_recorder_current_dump", str, "",
                          "The file with the path of the current API dump")
        loader.add_option("api_recorder_running", str, "", "The file made once mitmdump listens")

    @ends_on_error
    def running(self):
        self.loop = asyncio.get_running_loop()
        Path(ctx.options.api_recorder_running).touch()

    @ends_on_error
    def requestheaders(self, flow):
        dump = Path(ctx.options.api_recorder_current_dump).read_text()
        request_body = None
        length = flow.request.headers.get("content-length")
        if length is None or int(length) > STREAM_REQUEST_OVER:
            request_body = bytearray()
            flow.request.stream = collector(request_body)
        self.active[flow.id] = flow, dump, request_body, bytearray()

    @ends_on_error
    def responseheaders(self, flow):
        flow.response.stream = collector(self.active[flow.id][3])

    @ends_on_error
    def response(self, flow):
        self.record(flow)

    @ends_on_error
    def error(self, flow):
        self.record(flow)

    def done(self):
        self.record_active()
        self.finish_writing()

    def end(self, error):
        """End mitmdump for *error*, once the requests in progress are recorded as far as that
        works. The error is its last output, which the Launcher shows. Only in the event loop."""
        self.record_active()
        self.finish_writing()
        print(f"cannot record the API requests: {type(error).__name__}: {error}", file=sys.stderr,
              flush=True)
        os._exit(1)  # after sys.exit, mitmproxy would print a traceback

    def record_active(self):
        """Have the requests still in progress recorded, as far as that works."""
        for flow, _, _, _ in list(self.active.values()):
            try:
                self.record(flow)
            except Exception as e:
                print(f"{flow.request.path}: not recorded: {e}", file=sys.stderr)

    def record(self, flow):
        """Have *flow* written: a copy of it as it is now, with the bodies kept here."""
        if flow.id not in self.active:
            return
        _, dump, request_body, response_body = self.active.pop(flow.id)
        copy = flow.copy()  # cheap: mitmproxy keeps no streamed body
        if request_body is not None:
            copy.request.raw_content = bytes(request_body)
        if copy.response:
            copy.response.raw_content = bytes(response_body)
        self.to_write.put((copy, dump))

    def finish_writing(self):
        """Wait until all that is queued is written."""
        if self.writer.is_alive():
            self.to_write.put(None)
            self.writer.join()

    def write_queued(self):
        """The writer: writes what is queued, in order. At the first error it has mitmdump end,
        and goes on with the rest, as far as that works."""
        while (item := self.to_write.get()) is not None:
            flow, dump = item
            try:
                write(flow, dump)
            except Exception as e:
                if self.write_failed:
                    print(f"{flow.request.path}: not recorded: {e}", file=sys.stderr)
                else:
                    self.write_failed = True
                    self.loop.call_soon_threadsafe(self.end, e)


addons = [ApiRecorderAddon()]
