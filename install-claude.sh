#!/bin/bash
# Install the Claude firejail launcher, profile, netfilter, global CLAUDE.md, skills and agents from the committed
# state of this directory's main branch, whichever branch is checked out; uncommitted changes
# are not installed.
# The files (FILES here and the desktop app's, from desktop/install-claude-desktop.sh) are
# installed by install-files: those updated since the last install (the local branch installed)
# are shown as git log and git diff --stat and installed after one question; each one changed
# outside the repo gets a question of its own (d shows its diff). Declining one stops the install,
# as Ctrl-C does, before the branch installed is set. Replaced files are backed up: commands to
# $BIN_DIR/backup (out of PATH), others next to the file; command backups older than 14 days
# are removed.
# A name ending in .in is a Jinja2 template, rendered first (render-template: ip("<host>") is
# the host's address, template-options.ini gives the variables), in the commit installed and in
# the one installed last alike. Addresses looked up are saved in hosts-cache.ini (untracked,
# next to this script) and used for a host that does not resolve (e.g. a printer switched off);
# if the render fails (a host neither resolves nor is saved, a variable is missing), that file is
# skipped.
# Files no longer installed (OBSOLETE) are removed after asking, kept as a backup.
# Then install automode.json, permissions.json and settings.json (those that exist) into
# ~/.claude/settings.json (install-settings: one diff, one question, backup).
# Then run desktop/install-claude-desktop.sh --app (from the same clone) for the Claude desktop
# app itself.
# Then set the local branch installed (never pushed) to the commit installed from.
#
# Env: CLAUDE_BIN_DIR (default ~/local/bin), CLAUDE_FIREJAIL_DIR (default ~/.config/firejail)
set -eu

REPO="$(cd "$(dirname "$0")" && pwd -P)"
# Install from a fresh clone instead of running git in REPO: REPO is writable from the sandbox,
# and its .git config or attributes (hooks, fsmonitor, filters) could run commands here.
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
SRC="$TMP/src"
# The commit installed last (the local branch installed), when there is one
from=""
recorded=""
# not_recorded REASON: say that the branch installed was not set, and stop
not_recorded() {
  echo >&2
  echo "$1: branch installed not updated${from:+ (stays at $(git -C "$SRC" log --oneline -1 "$from"))};" >&2
  echo "files installed before stay installed" >&2
  exit "$2"
}
trap '[ -n "$recorded" ] && { echo; echo "Interrupted" >&2; exit 130; }; not_recorded Interrupted 130' INT
git clone -q --branch main --single-branch "file://$REPO" "$SRC"
echo "installing $(git -C "$SRC" log --oneline -1)"
BIN_DIR="${CLAUDE_BIN_DIR:-$HOME/local/bin}"
FJ_DIR="${CLAUDE_FIREJAIL_DIR:-$HOME/.config/firejail}"
STAMP="$(date +%Y%m%d-%H%M%S)"

# name  destination dir  mode  [installed name, default: name]
FILES="
claude-launcher       $BIN_DIR 755 claude
claude-jail-wrapper   $BIN_DIR 755 claude-bin
jail-bin/xclip-standin $HOME/.claude-code/bin 755 xclip
claude-freeze         $BIN_DIR 755
hass-curl             $BIN_DIR 755
hass-grafana-curl     $BIN_DIR 755
hass-sync             $BIN_DIR 755
curl-bambulab         $BIN_DIR 755
planka-curl           $BIN_DIR 755
claude-share          $BIN_DIR 755
claude-access         $BIN_DIR 755
claude.profile.in     $FJ_DIR  644 claude.profile
non-local.net         $FJ_DIR  644
non-local-and-ha.net.in $FJ_DIR 644 non-local-and-ha.net
non-local6.net        $FJ_DIR  644
dynamic-hosts         $HOME/.config/claude-access 644
access-broker/access_broker/__init__.py $HOME/.claude-code/access-broker/access_broker 644 __init__.py
access-broker/access_broker/rules.py $HOME/.claude-code/access-broker/access_broker 644 rules.py
access-broker/access_broker/settings.py $HOME/.claude-code/access-broker/access_broker 644 settings.py
access-broker/access_broker/curl.py $HOME/.claude-code/access-broker/access_broker 644 curl.py
access-broker/access_broker/broker.py $HOME/.claude-code/access-broker/access_broker 644 broker.py
access-broker/access_broker/server.py $HOME/.claude-code/access-broker/access_broker 644 server.py
access-broker/access_broker/service.py $HOME/.claude-code/access-broker/access_broker 644 service.py
access-broker/access_broker/box.py $HOME/.claude-code/access-broker/access_broker 644 box.py
access-broker/access_broker/panel.py $HOME/.claude-code/access-broker/access_broker 644 panel.py
claude-global.md      $HOME/.claude 644 CLAUDE.md
grafana-dashboard-rules.md $HOME/.claude 644
skills/debug-in-steps/SKILL.md  $HOME/.claude/skills/debug-in-steps 644 SKILL.md
skills/be-precise/SKILL.md      $HOME/.claude/skills/be-precise     644 SKILL.md
skills/brief-report/SKILL.md    $HOME/.claude/skills/brief-report   644 SKILL.md
skills/human-readable/SKILL.md  $HOME/.claude/skills/human-readable 644 SKILL.md
skills/structured-change/SKILL.md $HOME/.claude/skills/structured-change 644 SKILL.md
skills/intermediate-self-review/SKILL.md $HOME/.claude/skills/intermediate-self-review 644 SKILL.md
skills/independent-review/SKILL.md $HOME/.claude/skills/independent-review 644 SKILL.md
skills/self-improvement-review/SKILL.md  $HOME/.claude/skills/self-improvement-review 644 SKILL.md
skills/self-improvement-review/extract.py $HOME/.claude/skills/self-improvement-review 644 extract.py
skills/self-improvement-review/find.js   $HOME/.claude/skills/self-improvement-review 644 find.js
skills/self-improvement-review/draft.js  $HOME/.claude/skills/self-improvement-review 644 draft.js
skills/self-improvement-review/turns.py  $HOME/.claude/skills/self-improvement-review 644 turns.py
skills/self-improvement-review/merge.py  $HOME/.claude/skills/self-improvement-review 644 merge.py
skills/self-improvement-review/diffs.py  $HOME/.claude/skills/self-improvement-review 644 diffs.py
skills/self-improvement-review/applied.py $HOME/.claude/skills/self-improvement-review 644 applied.py
skills/self-improvement-note/SKILL.md $HOME/.claude/skills/self-improvement-note 644 SKILL.md
skills/reasoning-note/SKILL.md $HOME/.claude/skills/reasoning-note 644 SKILL.md
home-skills/bambulab-printers/SKILL.md $HOME/.claude/skills/bambulab-printers 644 SKILL.md
home-skills/planka/SKILL.md     $HOME/.claude/skills/planka         644 SKILL.md
home-skills/home-assistant/SKILL.md $HOME/.claude/skills/home-assistant 644 SKILL.md
agents/hass-reviewer.md         $HOME/.claude/agents                644 hass-reviewer.md
agents/independent-code-review.md $HOME/.claude/agents 644 independent-code-review.md
"

# backup_path FILE: where FILE's backup goes. Commands are backed up into $BIN_DIR/backup, not
# next to them: launchers such as gmrun offer every file in a PATH directory as a command,
# executable or not. Other files are backed up next to them.
backup_path() {
  if [ "$(dirname "$1")" = "$BIN_DIR" ]; then
    mkdir -p "$BIN_DIR/backup"
    echo "$BIN_DIR/backup/$(basename "$1").bak.$STAMP"
  else
    echo "$1.bak.$STAMP"
  fi
}

# Remove command backups (in $BIN_DIR/backup) older than 14 days, by the stamp in their name.
prune_backups() {
  cutoff="$(date -d '14 days ago' +%Y%m%d-%H%M%S)"
  for f in "$BIN_DIR"/backup/*.bak.*; do
    s="${f##*.bak.}"
    [ -f "$f" ] && [[ $s =~ ^[0-9]{8}-[0-9]{6}$ && $s < $cutoff ]] || continue
    rm -f "$f"
    echo "removed    $f (older than 14 days)"
  done
}

printf '%s\n' "$FILES" > "$TMP/files"
"$SRC/desktop/install-claude-desktop.sh" --files-table >> "$TMP/files"

# prepare TREE: render the templates and generate the desktop app's CLAUDE.md in TREE. Errors
# are shown for this commit's tree only (QUIET=1 for the old one).
prepare() {
  err=/dev/stderr; [ -z "${QUIET:-}" ] || err=/dev/null
  {
    while read -r name _ <&3; do
      case "$name" in
        *.in) "$SRC/render-template" --hosts-cache "$REPO/hosts-cache.ini" "$1/$name" "$1/${name%.in}" || true ;;
      esac
    done 3<"$TMP/files"
    "$SRC/desktop/install-claude-desktop.sh" --prepare "$1" || [ -n "${QUIET:-}" ]
  } 2>"$err"
}
prepare "$SRC"

# The tree as last installed (the local branch installed), to tell the files updated since then
# from those changed outside the repo; without it, install-files shows every file that differs.
old=()
if git -C "$SRC" fetch -q origin refs/heads/installed 2>/dev/null; then
  from="$(git -C "$SRC" rev-parse FETCH_HEAD)"
  mkdir "$TMP/old"
  git -C "$SRC" archive "$from" | tar -x -C "$TMP/old"
  QUIET=1 prepare "$TMP/old"
  old=("$TMP/old" "$from")
fi
"$SRC/install-files" "$TMP/files" "$SRC" "${old[@]}" || not_recorded "Install stopped" 1

# name  directory: files an earlier version installed, no longer used
OBSOLETE="
claude-new            $BIN_DIR
statusline-command.sh $HOME/.claude
SKILL.md              $HOME/.claude/skills/change-workflow
SKILL.md              $HOME/.claude/skills/write-report
SKILL.md              $HOME/.claude/skills/session-review
extract.py            $HOME/.claude/skills/session-review
find.js               $HOME/.claude/skills/session-review
draft.js              $HOME/.claude/skills/session-review
"

remove_one() {
  dst="$2/$1"
  [ -e "$dst" ] || return 0
  echo
  printf 'Remove %s (no longer installed)? [y/N] ' "$dst"
  read -r answer || answer=n
  case "$answer" in
    y|Y) ;;
    *) echo "kept       $dst"; return 0 ;;
  esac
  bak="$(backup_path "$dst")"
  mv "$dst" "$bak"
  chmod a-x "$bak"
  echo "removed    $dst (backup $bak)"
}

while read -r name dir <&3; do
  [ -n "$name" ] || continue
  remove_one "$name" "$dir"
done 3<<EOF
$OBSOLETE
EOF
prune_backups

# Install the auto mode sections, permission rules and other settings into the user settings.
rules=()
for f in automode.json permissions.json settings.json; do
  [ ! -f "$SRC/$f" ] || rules+=("$SRC/$f")
done
if [ ${#rules[@]} -gt 0 ]; then
  echo
  "$SRC/install-settings" "${rules[@]}"
fi

# The desktop app itself (its files are installed above): downloaded only when the pinned version
# is not unpacked yet. A failure does not stop the rest.
echo
echo "=== Claude desktop app"
"$SRC/desktop/install-claude-desktop.sh" --app || echo "Warning: desktop app install failed" >&2

# The local branch installed records the commit installed from. Written as
# its ref file, without running git in REPO (see the clone above): by rename, so a symlink planted
# there is replaced, not followed; skipped when a directory on the way is a symlink.
HEADS="$REPO/.git/refs/heads"
echo
if [ -L "$REPO/.git" ] || [ -L "$REPO/.git/refs" ] || [ -L "$HEADS" ] || [ ! -d "$HEADS" ]; then
  echo "Warning: $HEADS is a symlink or missing; branch installed not updated" >&2
else
  tmp="$(mktemp "$HEADS/.installed.XXXXXX")"
  git -C "$SRC" rev-parse HEAD > "$tmp"
  mv -fT "$tmp" "$HEADS/installed"
  echo "branch     installed = $(git -C "$SRC" log --oneline -1)"
  recorded=1
fi

echo
echo "Running AI-* sessions keep the old profile until restarted."

