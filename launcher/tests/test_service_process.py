"""Tests of ServiceProcess."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from service_process import ServiceProcess  # noqa: E402


@pytest.fixture
def ended(tmp_path):
    """A function that runs a shell script and returns how_it_ended after it"""
    def ended(script):
        service = ServiceProcess("test", ["sh", "-c", script], print, tmp_path / "output")
        service.start()
        service.process.wait()
        return service.how_it_ended()
    return ended


@pytest.mark.parametrize("script, reason", [
    ("echo the first line; echo the reason; echo; exit 3", "test ended with code 3: the reason"),
    ("exit 0", "test ended with code 0"),
    ("printf 'a\\033[2Jb\\n'; exit 1", "test ended with code 1: a[2Jb"),
    ("head -c 100000 /dev/zero | tr '\\0' x; echo; echo the reason; exit 1",
     "test ended with code 1: the reason"),
    ("rm \"$(readlink /proc/self/fd/2)\"; exit 1", "test ended with code 1; its output cannot be read"),
])
def test_how_it_ended(ended, script, reason):
    assert ended(script).startswith(reason)


def test_output_of_the_last_run_only(ended):
    ended("echo of the run before; exit 1")
    assert ended("exit 1") == "test ended with code 1"


def test_it_has_not_ended(tmp_path):
    service = ServiceProcess("test", ["sleep", "30"], print, tmp_path / "output")
    assert service.how_it_ended() is None  # not started
    service.start()
    assert service.how_it_ended() is None
    process = service.process
    service.stop()
    assert process.returncode is not None
    assert service.how_it_ended() is None  # the Launcher stopped it
