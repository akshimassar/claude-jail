"""Tests of the commands in settings.json (each setup's) through which Original Claude Code calls
the Launcher: the Hooks and the Status line. Here this process is the claude that runs them."""
import json
import os
import select
import socket
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
# The commands find send-to-launcher in PATH, as in the sandbox
PATH = f"{ROOT / 'jail-bin'}:{os.environ['PATH']}"
SETTINGS = [ROOT / "settings.json", *ROOT.glob("[!.]*/settings.json")]


def commands():
    """Each different command, once"""
    found = set()
    for path in SETTINGS:
        settings = json.loads(path.read_text())
        found.add(settings["statusLine"]["command"])
        found.update(hook["command"] for groups in settings["hooks"].values()
                     for group in groups for hook in group["hooks"])
    return sorted(found)


@pytest.fixture
def called(tmp_path):
    """called(command, pid): whether *command* calls the Launcher, with *pid* as
    ORIGINAL_CLAUDE_CODE_PID (None: not set)"""
    listener = socket.socket(socket.AF_UNIX)
    listener.bind(str(tmp_path / "s"))
    listener.listen()

    def called(command, pid):
        env = {name: value for name, value in os.environ.items() if name != "ORIGINAL_CLAUDE_CODE_PID"}
        env["PATH"] = PATH
        env["CLAUDE_LAUNCHER_SOCKET"] = str(tmp_path / "s")
        if pid is not None:
            env["ORIGINAL_CLAUDE_CODE_PID"] = str(pid)
        p = subprocess.Popen(["sh", "-c", command], env=env, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE)
        p.stdin.write(b"{}")
        p.stdin.close()
        # The status line command waits for the answer, so the call is taken while it runs
        answered = False
        while not answered:
            ended = p.poll() is not None  # first: a call made before the end is still taken
            if select.select([listener], [], [], 0 if ended else 0.01)[0]:
                conn, _ = listener.accept()
                while conn.recv(4096):
                    pass
                conn.close()
                answered = True
            elif ended:
                break
        assert p.wait(timeout=10) == 0
        p.stdout.close()
        return answered
    yield called
    listener.close()


@pytest.mark.parametrize("command", commands())
def test_only_original_claude_code_calls(called, command):
    assert called(command, os.getpid())
    assert not called(command, os.getppid())  # another claude, run inside it


@pytest.mark.parametrize("command", commands())
def test_calls_pass_without_the_pid(called, command):
    assert called(command, None)


@pytest.mark.parametrize("command", commands())
def test_fails_without_the_socket(command, tmp_path):
    env = {name: value for name, value in os.environ.items() if name != "ORIGINAL_CLAUDE_CODE_PID"}
    env |= {"PATH": PATH, "CLAUDE_LAUNCHER_SOCKET": str(tmp_path / "missing")}
    r = subprocess.run(["sh", "-c", command], env=env, input=b"{}", capture_output=True, timeout=10)
    assert r.returncode == 1 and r.stdout == b"" and b"No such file" in r.stderr


@pytest.mark.parametrize("command", commands())
def test_nothing_where_no_launcher_socket_is_meant_to_be(command):
    env = {name: value for name, value in os.environ.items()
           if name not in ("ORIGINAL_CLAUDE_CODE_PID", "CLAUDE_LAUNCHER_SOCKET")} | {"PATH": PATH}
    r = subprocess.run(["sh", "-c", command], env=env, input=b"{}", capture_output=True, timeout=10)
    assert (r.returncode, r.stdout, r.stderr) == (0, b"", b"")
