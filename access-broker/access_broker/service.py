"""The broker as the launcher runs it: in a thread of the launcher's own process, one for each
launcher, across the runs of claude.

It listens on a Unix socket, which Claude Code in the sandbox connects to (MCP, as over stdio:
one JSON message per line; socat relays it). The prompts for the user reach the launcher's
thread through read(), which a descriptor (fileno) tells it to call; the answers go back
through answer()."""
import asyncio
import os
import socket
import threading
from collections.abc import Callable
from pathlib import Path

import anyio
from mcp.server.stdio import stdio_server

from .broker import Broker
from .server import make_server
from .settings import GLOBAL_FILE, SettingsError

# How long a Unix socket's path can be (sun_path, less its final NUL)
SOCKET_PATH_MAX = 107
# How often the waiting requests are looked at again under the settings as they are now,
# seconds (they change outside this process too)
RECHECK = 1


class StartError(Exception):
    """The broker could not be started; the message says why."""


def hang_up(conn: socket.socket) -> None:
    """End the connection: the reads waiting on it (in threads) return."""
    try:
        conn.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


async def serve_connection(broker: Broker, conn: socket.socket) -> None:
    """Serve one MCP client on *conn* until it disconnects."""
    with conn:
        try:
            # The SDK's stdio transport, on the connection in place of stdin and stdout
            reader = anyio.wrap_file(conn.makefile("r", encoding="utf-8", errors="replace"))
            writer = anyio.wrap_file(conn.makefile("w", encoding="utf-8"))
            server = make_server(broker)
            async with stdio_server(stdin=reader, stdout=writer) as (read_stream, write_stream):
                await server.run(read_stream, write_stream,
                                 server.create_initialization_options())
        except (OSError, anyio.BrokenResourceError, anyio.ClosedResourceError):
            pass  # the client is gone
        finally:
            hang_up(conn)


class Service:
    """The broker of one launcher, running in a thread of its own."""

    def __init__(self, socket_path: Path, directory: Path, files_dir: Path,
                 global_file: Path = GLOBAL_FILE, log: Callable[[str], None] = lambda text: None):
        """Start the broker for the project *directory*, listening on *socket_path* (only
        this user's processes may connect), giving response bodies as files in *files_dir*
        (the sandbox's TMPDIR; removed at the end). Returns once it listens; StartError when
        it cannot (the settings cannot be read, the socket cannot be made)."""
        self.socket_path = Path(socket_path)
        self.log = log
        self.error = None            # why it ended, when it ended on its own
        self.ended = False           # its thread is done
        self.prompts = []            # the prompts the launcher has not read yet
        self.token_paths = []        # settings files with a resource written that needs a token
        self.lock = threading.Lock()
        if len(os.fsencode(self.socket_path)) > SOCKET_PATH_MAX:
            raise StartError(f"the socket's path {socket_path} is longer than "
                             f"{SOCKET_PATH_MAX} bytes")
        self.broker = Broker(global_file, directory, files_dir, self._on_prompt,
                             self._on_token)
        try:
            self.broker.store.load()
        except SettingsError as e:
            raise StartError(f"the settings: {e}") from None
        try:
            self.socket_path.unlink(missing_ok=True)
            self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        except OSError as e:
            raise StartError(f"the socket {socket_path}: {e.strerror}") from None
        try:
            umask = os.umask(0o177)  # made 0600 from the start
            try:
                self.listener.bind(str(self.socket_path))
            finally:
                os.umask(umask)
            self.listener.listen()
            self.listener.setblocking(False)
        except OSError as e:
            self.listener.close()
            raise StartError(f"the socket {socket_path}: {e.strerror}") from None
        self.wake_r, self.wake_w = os.pipe()
        os.set_blocking(self.wake_r, False)
        self.loop = None             # the thread's event loop, once it runs
        self.started = threading.Event()
        self.thread = threading.Thread(target=self._run, name="access-broker", daemon=True)
        self.thread.start()
        self.started.wait()

    # --- the launcher's side ---------------------------------------------------------

    def fileno(self) -> int:
        """The descriptor that is readable when read() has something."""
        return self.wake_r

    def read(self) -> tuple[list[dict | None], bool]:
        """The prompts that came (each replaces the one before; None: no prompt any more), and
        whether the broker still runs: once it does not, there is no prompt either (and
        self.error says why)."""
        try:
            while os.read(self.wake_r, 4096):
                pass
        except OSError:  # nothing more to read now, or stopped
            pass
        with self.lock:
            prompts, self.prompts = self.prompts, []
        alive = not self.ended
        if not alive:
            prompts.append(None)
        return prompts, alive

    def token_files(self) -> list[Path]:
        """The settings files a resource that needs a token was written to, since the last
        call of this (read() wakes the launcher for them): the user is to put it in."""
        with self.lock:
            paths, self.token_paths = self.token_paths, []
        return paths

    def answer(self, prompt_id: int, key: str) -> None:
        """The user's answer *key* to the prompt *prompt_id*."""
        if self.loop and not self.ended:
            try:
                self.loop.call_soon_threadsafe(self._answer, prompt_id, key)
            except RuntimeError:  # it has just ended: the answer is to nothing
                pass

    def stop(self, timeout: float = 5) -> None:
        """End the broker: the waiting requests and the connections end, the socket and the
        response files are removed."""
        if self.loop and self.thread.is_alive():
            try:
                self.loop.call_soon_threadsafe(self.stopping.set)
            except RuntimeError:  # it is ending already
                pass
            self.thread.join(timeout)
        if not self.thread.is_alive():
            for fd in (self.wake_r, self.wake_w):
                try:
                    os.close(fd)
                except OSError:
                    pass
            self.wake_r = self.wake_w = -1

    # --- the broker's thread ---------------------------------------------------------

    def _on_token(self, path: Path) -> None:
        with self.lock:
            self.token_paths.append(path)
        self._wake()

    def _on_prompt(self, prompt: dict | None) -> None:
        with self.lock:
            self.prompts.append(prompt)
        self._wake()

    def _wake(self) -> None:
        try:
            os.write(self.wake_w, b"p")
        except OSError:
            pass  # full: it is readable already; closed: the launcher has stopped it

    def _answer(self, prompt_id: int, key: str) -> None:
        try:
            self.broker.answer(prompt_id, key)
        except Exception as e:  # the answer is lost, the broker goes on
            self.log(f"answer {key} to {prompt_id}: {e!r}")

    def _run(self) -> None:
        try:
            asyncio.run(self._main())
        except BaseException as e:
            self.error = f"{type(e).__name__}: {e}"
            self.log(f"ended: {self.error}")
        finally:
            self.ended = True  # first: read() woken by this sees it
            self.started.set()
            self._wake()

    async def _main(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.stopping = asyncio.Event()
        self.started.set()
        connections = {}  # task: its connection

        async def accept() -> None:
            while True:
                conn, _ = await self.loop.sock_accept(self.listener)
                conn.setblocking(True)
                task = asyncio.ensure_future(serve_connection(self.broker, conn))
                connections[task] = conn
                task.add_done_callback(lambda task: connections.pop(task, None))

        async def follow_settings() -> None:
            while True:
                await asyncio.sleep(RECHECK)
                try:
                    self.broker.recheck()
                except Exception as e:  # goes on following: the next look may work
                    self.log(f"looking at the settings again: {e!r}")

        tasks = [asyncio.ensure_future(accept()), asyncio.ensure_future(follow_settings()),
                 asyncio.ensure_future(self.stopping.wait())]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()  # an error of accept() ends the broker, with it
        finally:
            for task in tasks:
                task.cancel()
            for task, conn in list(connections.items()):
                hang_up(conn)  # first: a task ends only once its reads have returned
                task.cancel()
            await asyncio.gather(*tasks, *connections, return_exceptions=True)
            self.listener.close()
            self.socket_path.unlink(missing_ok=True)
            self.broker.remove_files()  # kept while the broker runs
            self._on_prompt(None)
