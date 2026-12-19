"""The access broker (access-broker/ in the sources): its package access_broker, installed to
~/.claude-jail/access-broker, where the launcher imports it from. The installer of
each host installs FILES."""
from __future__ import annotations

from . import core

DIR = core.HOME + "/.claude-jail/access-broker/access_broker"

# name (relative to the sources), destination dir, mode, installed name
FILES = [
    (f"access-broker/access_broker/{f}", DIR, 0o644, f)
    for f in ["__init__.py", "rules.py", "settings.py", "curl.py", "broker.py", "server.py",
              "service.py", "box.py", "panel.py"]
]
