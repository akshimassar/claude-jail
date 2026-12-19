"""The API recorder's part on the Host: the service processes Original Claude Code's API requests pass
through, and the files they are recorded in, the API dumps.

    the Sandbox -> socket_path -> socat -> mitmdump (api_recorder_addon.py) -> api.anthropic.com

mitmdump listens only on TCP, hence socat: a Sandbox reaches the Host through a Unix socket only.
mitmdump is in reverse mode, so whatever a request names as its host, it goes to UPSTREAM: the
Sandbox gets no way around its Firewall rules.

The requests are recorded in one API dump after another: new_dump starts the next one, by writing
its path to a file, which the addon reads at the start of each request.

Knows nothing of the terminal, the Sandbox or Sessions: the Launcher says when to start a new API
dump, and asks how_it_ended as of a ServiceProcess."""
import os
import re
import shutil
import socket
import time
from pathlib import Path

from service_process import ServiceProcess

UPSTREAM = "https://api.anthropic.com"
ADDON = Path(__file__).resolve().with_name("api_recorder_addon.py")
PROGRAMS = ("mitmdump", "socat", "setpriv")
# How long mitmdump and socat may take at the start until they listen
START_TIMEOUT = 20
# The kernel's limit on a Unix socket's path; socat would cut a longer one
SOCKET_PATH_MAX = 107


class RecordingError(Exception):
    """The API requests cannot be recorded; the text says why."""


def socat_path(path):
    """*path* for a socat address, where the characters socat gives a meaning are escaped."""
    return re.sub(r"([^\w/.-])", r"\\\1", str(path))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def listens(socket_path):
    with socket.socket(socket.AF_UNIX) as s:
        return s.connect_ex(str(socket_path)) == 0


def remove_old_dumps(dump_dir, keep_days, log):
    """Remove the API dumps in *dump_dir* that were not written to for *keep_days* days."""
    oldest = time.time() - keep_days * 24 * 3600
    for path in dump_dir.glob("*.flows"):
        try:
            if path.stat().st_mtime < oldest:
                path.unlink()
                log(f"removed {path.name}: not written to for {keep_days} days")
        except FileNotFoundError:  # another Launcher instance removed it
            pass
        except OSError as e:
            log(f"cannot remove {path.name}: {e}")


class ApiRecorder:
    def __init__(self, name, dump_dir, state_dir, socket_path, log, upstream=UPSTREAM):
        """Record what comes in on the Unix socket *socket_path* into API dumps in *dump_dir*,
        whose names start with *name* (unique among the recorders that run). mitmproxy's own files,
        the path of the current API dump and the programs' output are kept in *state_dir*; *log* is
        called with what happens here."""
        self.name, self.dump_dir, self.state_dir = name, dump_dir, state_dir
        self.socket_path, self.log = socket_path, log
        self.current_dump_path = state_dir / f"{name}.current-dump"
        self.running_path = state_dir / f"{name}.running"  # the addon makes it
        # A copy: mitmdump loads the addon again when its file changes, as at an install
        self.addon_path = state_dir / f"{name}.addon.py"
        # Those given out: the file is there only once the first response has ended
        self.dump_paths = set()
        self.port = free_port()
        # setpriv: they end with the Launcher, even when it is killed
        end_with_launcher = ["setpriv", "--pdeathsig", "TERM"]
        self.mitmdump = ServiceProcess("mitmdump", [
            *end_with_launcher, "mitmdump", "--mode", f"reverse:{upstream}",
            "--listen-host", "127.0.0.1", "--listen-port", str(self.port),
            "--scripts", str(self.addon_path),
            "--set", f"api_recorder_current_dump={self.current_dump_path}",
            "--set", f"api_recorder_running={self.running_path}",
            "--set", f"confdir={state_dir / 'mitmproxy'}",
            "--set", "termlog_verbosity=warn", "--set", "flow_detail=0"],
            log, state_dir / f"{name}.mitmdump.log")
        self.socat = ServiceProcess("socat", [
            *end_with_launcher, "socat",
            f"UNIX-LISTEN:{socat_path(socket_path)},mode=600,unlink-early,fork",
            f"TCP:127.0.0.1:{self.port}"], log, state_dir / f"{name}.socat.log")

    def start(self):
        """Start recording; it works when this returns, else a RecordingError."""
        missing = [p for p in PROGRAMS if not shutil.which(p)]
        if missing:
            raise RecordingError(f"not installed: {', '.join(missing)}")
        if len(os.fsencode(self.socket_path)) > SOCKET_PATH_MAX:
            raise RecordingError(f"the socket's path is longer than {SOCKET_PATH_MAX} bytes: "
                             f"{self.socket_path}")
        try:
            self.dump_dir.mkdir(parents=True, exist_ok=True)
            os.chmod(self.dump_dir, 0o750)
            self.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.socket_path.unlink(missing_ok=True)
            self.running_path.unlink(missing_ok=True)
            shutil.copyfile(ADDON, self.addon_path)
            self.new_dump()
            self.mitmdump.start()
            # Not whether the port is open: another program may have taken it
            self.wait_until(self.mitmdump, self.running_path.exists)
            self.socat.start()
            self.wait_until(self.socat, lambda: listens(self.socket_path))
        except (OSError, RecordingError) as e:
            self.stop()
            raise RecordingError(str(e)) from None

    def wait_until(self, service, listening):
        end = time.monotonic() + START_TIMEOUT
        while True:
            if ended := service.how_it_ended():
                raise RecordingError(ended)
            if listening():
                return
            if time.monotonic() > end:
                raise RecordingError(f"{service.name} does not listen after {START_TIMEOUT} s")
            time.sleep(0.05)

    def new_dump(self):
        """Record the requests that start from now on in a new API dump; a RecordingError when that
        cannot be."""
        name = f"{self.name}_{time.strftime('%Y-%m-%d_%H-%M-%S')}"
        path, n = self.dump_dir / f"{name}.flows", 1
        while path in self.dump_paths or path.exists():  # another one in the same second
            n += 1
            path = self.dump_dir / f"{name}_{n}.flows"
        self.dump_paths.add(path)
        temporary = self.current_dump_path.with_suffix(".new")
        try:
            temporary.write_text(str(path))
            os.replace(temporary, self.current_dump_path)
        except OSError as e:
            raise RecordingError(f"no new API dump: {e}") from None
        self.log(f"records in {path.name}")

    def how_it_ended(self):
        """As ServiceProcess.how_it_ended, of the first service process that ended, if any."""
        return self.mitmdump.how_it_ended() or self.socat.how_it_ended()

    def stop(self):
        self.socat.stop()
        self.mitmdump.stop()
        self.socket_path.unlink(missing_ok=True)
        for path in (self.current_dump_path, self.running_path, self.addon_path):
            path.unlink(missing_ok=True)
