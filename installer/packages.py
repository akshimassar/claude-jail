"""The Arch packages an installer part needs, offered when missing: the first step of each
installer, before the templates are rendered (they need python-jinja) and before the other
questions.

ensure(names) checks NAMES with pacman -T, which prints the ones not satisfied as given (with
any version requirement), so a package that provides a name counts (iptables-nft for iptables).
Nothing missing: no question. Missing ones are listed and asked about once; on yes,
sudo pacman -S --needed <missing> installs them right away and the install goes on. Declining (n,
end of input), pacman failing (the check or the install) or no sudo stops the install with no
files installed. Without pacman: a warning with the whole list, and the install goes on.

A name may carry a version requirement ("python-mcp>=2"): pacman -T and pacman -S both take
it."""
from __future__ import annotations

import shutil
import subprocess

from . import core
from .core import ask, header, say

# The Claude Code part: the launcher, the sandbox, the helpers, the access broker, the installer
CLAUDE_CODE = ["firejail", "tmux", "socat", "xclip", "curl", "iptables", "sudo", "openssh",
               "procps-ng>=4", "python-jinja", "python-mcp>=2", "python-jsonschema", "python-yaml",
               "mitmproxy"]


def combine(*lists):
    """The names of LISTS in order, each once"""
    return list(dict.fromkeys(n for names in lists for n in names))


def ensure(names):
    """Check NAMES and offer the missing ones (see the module's doc). True: the install goes on;
    False: it stops (the reason is printed)."""
    if not shutil.which("pacman"):
        core.warn("Warning: no pacman; make sure these packages are installed: " + " ".join(names))
        return True
    r = subprocess.run(["pacman", "-T", *names], capture_output=True, text=True)
    # pacman -T: the unsatisfied ones on stdout, with a non-zero status; an error has none there
    missing = r.stdout.split()
    if r.returncode == 0:
        return True
    if not missing:
        core.warn(f"Error: pacman -T failed ({r.returncode}): {r.stderr.strip()}; "
                  "install stopped, no files installed")
        return False
    header("Packages missing")
    say("  " + " ".join(missing))
    if ask("Install them with sudo pacman -S --needed? [Y/n]") != "y":
        core.warn("declined   packages: install stopped, no files installed")
        return False
    if not shutil.which("sudo"):
        core.warn("Error: no sudo; install the packages as root: install stopped, no files installed")
        return False
    r = subprocess.run(["sudo", "pacman", "-S", "--needed", *missing])
    core.other_output()
    if r.returncode:
        core.warn(f"Error: pacman -S failed ({r.returncode}): install stopped, no files installed")
        return False
    return True
