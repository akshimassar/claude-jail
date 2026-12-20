"""The running Launchers (the program claude, claude-launcher in the sources): after an install,
each is told to restart, to run the installed version. A Launcher restarts itself on SIGUSR1, with
its Sandbox, and resumes its Session; when that would interrupt the Agent, it asks the user first.

SIGUSR1 ends a process that has no handler for it, so only the Launchers that have one are
matched, by all of these:
1. The command line starts as the kernel and env make it from the Launcher's first line
   (#!/usr/bin/env python3): python3, then the path of the installed Launcher, as given in BIN_DIR
   or with its symlinks resolved (as the Launcher starts itself). Others that contain the path (an
   editor, the tmux or shell that started the Launcher) or the name (Original Claude Code,
   claude-desktop, claude-freeze, ...) start differently.
2. It has a handler for SIGUSR1. A Launcher that is still starting, or only runs a subcommand, has
   none: it is left alone, and may go on in the version before.
3. It is this user's.

Between the match and the signal, a few milliseconds, a process can change: a Launcher that runs
itself again just then has no handler yet, and is ended."""
from __future__ import annotations

import os
import re
import signal
import subprocess

from . import core


def restartable() -> list[int]:
    """The pids of the Launchers that can be restarted (see the module's doc)."""
    installed = core.BIN_DIR + "/claude"
    paths = "|".join(re.escape(p) for p in dict.fromkeys([installed, os.path.realpath(installed)]))
    r = subprocess.run(["pgrep", "--euid", str(os.geteuid()), "--signal", "USR1",
                        "--require-handler", "--full", f"^python3 ({paths})( |$)"],
                       capture_output=True, text=True)
    if r.returncode > 1:  # 1: none
        raise RuntimeError(f"pgrep failed ({r.returncode}): {r.stderr.strip()}")
    return [int(pid) for pid in r.stdout.split()]


def restart_running() -> None:
    """Tell the running Launchers to restart, without asking here. A failure is a warning: the
    install is done by then."""
    try:
        pids = restartable()
    except (OSError, RuntimeError) as e:
        core.warn(f"Warning: the running launchers are not restarted: {e}")
        return
    core.say()
    for pid in pids:
        try:
            os.kill(pid, signal.SIGUSR1)
        except ProcessLookupError:  # it ended meanwhile
            continue
        except OSError as e:
            core.warn(f"Warning: the launcher (pid {pid}) is not restarted: {e}")
            continue
        core.say(f"restarting launcher (pid {pid}); it asks first if its agent is working")
