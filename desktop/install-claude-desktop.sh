#!/bin/bash
# Install the Claude desktop app (Anthropic's official .deb) for this user, without dpkg or root,
# and its files: the launcher (claude-desktop), the in-jail script (claude-desktop-session), the
# firejail profile (claude-desktop.profile), ~/.config/xpra/xpra.conf and the app's global
# CLAUDE.md (~/claude-desktop/home/.claude/CLAUDE.md, from CLAUDE.global.md) with its
# CLAUDE.host.md (from desktop/CLAUDE.host.md), the shared skills and the
# independent-reviewer agents (into the app's own ~/.claude). install-claude.sh does all this
# too; this script is for the app alone. The installer is the Python package installer/ (see
# installer/desktop.py), run from a fresh clone: first the Arch packages it needs (also before
# --bump), the missing ones offered (see installer/packages.py); then every question first (the
# files like install-claude.sh asks them, the files no longer installed, the app's old
# versions), then the writes.
#
# Reads desktop/version and desktop/key.asc from the main branch of this repository, like
# install-claude.sh; uncommitted changes are not used.
#
#   install-claude-desktop.sh          install the pinned version (no-op if already current)
#                                      and the files
#   install-claude-desktop.sh --bump   verify Anthropic's signed apt index with key.asc and
#                                      rewrite desktop/version (working tree) to its newest
#                                      version; commit, then install
#
# Env: CLAUDE_DESKTOP_DIR (default ~/claude-desktop/install), CLAUDE_BIN_DIR (default
#      ~/local/bin), CLAUDE_FIREJAIL_DIR (default ~/.config/firejail)
set -eu

REPO="$(cd "$(dirname "$0")/.." && pwd -P)"
# Fresh clone instead of reading REPO: REPO is writable from the sandbox, and its .git config
# or attributes (hooks, fsmonitor, filters) could run commands here.
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
git clone -q --branch main --single-branch "file://$REPO" "$TMP/src"
echo "using      $(git -C "$TMP/src" log --oneline -1)"
python3 -I -B "$TMP/src/installer/main.py" desktop "$REPO" "$TMP/src" "$@"
