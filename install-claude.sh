#!/bin/bash
# Install the Claude firejail launcher, profile, netfilter, global CLAUDE.md, skills and agents from the committed
# state of this directory's main branch, whichever branch is checked out; uncommitted changes
# are not installed.
# The installer itself is the Python package installer/ (see installer/home.py), run from a
# fresh clone. First it checks the Arch packages the Claude Code and desktop parts need (pacman
# -T) and offers the missing ones (sudo pacman -S --needed); declining, or pacman failing, stops
# the install; without pacman it warns and goes on (see installer/packages.py). Then it asks
# every question first and writes nothing until all are answered. The
# files updated since the last install (the local branch installed) are shown as git log and
# git diff --stat under one question; each one changed outside the repo gets a question of its
# own (d shows its diff). Declining one, or Ctrl-C, stops with nothing installed. Then the files
# no longer installed, the settings (~/.claude/settings.json) and the desktop app's old versions
# are asked about. Then everything is written, the Claude desktop app installed, and the local
# branch installed set to the commit installed from. Last, every running
# launcher (claude) is told to restart, to run the new version: it resumes its session, and asks
# the user first when its agent is working (see installer/launchers.py).
#
# Env: CLAUDE_BIN_DIR (default ~/local/bin), CLAUDE_FIREJAIL_DIR (default ~/.config/firejail)
set -eu

REPO="$(cd "$(dirname "$0")" && pwd -P)"
# Install from a fresh clone instead of running git in REPO: REPO is writable from the sandbox,
# and its .git config or attributes (hooks, fsmonitor, filters) could run commands here.
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
SRC="$TMP/src"
git clone -q --branch main --single-branch "file://$REPO" "$SRC"

python3 -I -B "$SRC/installer/main.py" home "$REPO" "$SRC"

