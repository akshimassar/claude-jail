#!/bin/bash
# Install the Claude firejail launcher, profile, netfilter, global CLAUDE.md, skills and agents from the committed
# state of this directory's main branch, whichever branch is checked out; uncommitted changes
# are not installed.
# For each file: show a colored diff against the installed copy (a missing file counts
# as empty), ask before replacing, and back up the existing file when it differs.
# Backups of commands go to $BIN_DIR/backup (out of PATH), others next to the file;
# command backups older than 14 days are removed.
# A name ending in .in is a Jinja2 template, rendered first (render-template: ip("<host>") is
# the host's address, template-options.ini gives the variables). Addresses looked up are saved
# in hosts-cache.ini (untracked, next to this script) and used for a host that does not
# resolve (e.g. a printer switched off); if the render fails (a host neither resolves nor is
# saved, a variable is missing), that file is skipped.
# Files of the user's own that programs also write (SEEDS) are installed only where there is
# none yet, never replaced.
# Files no longer installed (OBSOLETE) are removed after asking, kept as a backup.
# Then install automode.json, permissions.json and settings.json (those that exist) into
# ~/.claude/settings.json (install-settings: diff, ask, backup; asks before deleting permission
# rules the repo does not give).
# Then run desktop/install-claude-desktop.sh (from the same clone) for the Claude desktop app.
# Then set the local branch installed (never pushed) to the commit installed from.
#
# Env: CLAUDE_BIN_DIR (default ~/local/bin), CLAUDE_FIREJAIL_DIR (default ~/.config/firejail)
set -eu

REPO="$(cd "$(dirname "$0")" && pwd -P)"
# Install from a fresh clone instead of running git in REPO: REPO is writable from the sandbox,
# and its .git config or attributes (hooks, fsmonitor, filters) could run commands here.
SRC="$(mktemp -d)"
trap 'rm -rf "$SRC"' EXIT
git clone -q --branch main --single-branch "file://$REPO" "$SRC"
echo "installing $(git -C "$SRC" log --oneline -1)"
BIN_DIR="${CLAUDE_BIN_DIR:-$HOME/local/bin}"
FJ_DIR="${CLAUDE_FIREJAIL_DIR:-$HOME/.config/firejail}"
STAMP="$(date +%Y%m%d-%H%M%S)"

# name  destination dir  mode  [installed name, default: name]
FILES="
claude                $BIN_DIR 755
claude-bin            $BIN_DIR 755
jail-bin/xclip        $HOME/.claude-code/bin 755 xclip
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
statusline-command.sh $HOME/.claude 644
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
skills/self-improvement-note/SKILL.md $HOME/.claude/skills/self-improvement-note 644 SKILL.md
skills/reasoning-note/SKILL.md $HOME/.claude/skills/reasoning-note 644 SKILL.md
home-skills/bambulab-printers/SKILL.md $HOME/.claude/skills/bambulab-printers 644 SKILL.md
home-skills/planka/SKILL.md     $HOME/.claude/skills/planka         644 SKILL.md
home-skills/home-assistant/SKILL.md $HOME/.claude/skills/home-assistant 644 SKILL.md
agents/hass-reviewer.md         $HOME/.claude/agents                644 hass-reviewer.md
agents/independent-code-review.md $HOME/.claude/agents 644 independent-code-review.md
"

# show_diff OLD-LABEL NEW-LABEL OLD NEW: delta side by side, changed lines on a
# dark background, changed words on a brighter one, syntax highlighted, when
# delta is installed; a coloured diff -u otherwise.
show_diff() {
  if command -v delta >/dev/null; then
    diff -u --label "$1" --label "$2" "$3" "$4" |
      delta --paging=never --side-by-side || true
  else
    diff -u --color=always --label "$1" --label "$2" "$3" "$4" || true
  fi
}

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

install_one() {
  name="$1"; dir="$2"; mode="$3"; dest="${4:-$1}"
  src="$SRC/$name"; dst="$dir/$dest"

  [ -f "$src" ] || { echo "Missing $src" >&2; return 1; }
  case "$name" in
    *.in)
      "$SRC/render-template" --hosts-cache "$REPO/hosts-cache.ini" "$src" "$SRC/${name%.in}" || { echo "skipped    $dst"; return 0; }
      src="$SRC/${name%.in}" ;;
  esac

  if [ -e "$dst" ]; then
    cmp -s "$src" "$dst" && [ "$(stat -c %a "$dst")" = "$mode" ] && { echo "unchanged  $dst"; return 0; }
    old="$dst"
  else
    old=/dev/null
  fi

  if ! cmp -s "$src" "$old"; then
    echo
    echo "=== $dst"
    show_diff "$dst" "$REPO/$name" "$old" "$src"
    echo
    printf 'Replace %s? [y/N] ' "$dst"
    read -r answer || answer=n
    case "$answer" in
      y|Y) ;;
      *) echo "skipped    $dst"; return 0 ;;
    esac
    if [ -e "$dst" ]; then
      bak="$(backup_path "$dst")"
      cp -p "$dst" "$bak"
      chmod a-x "$bak"
      echo "backup     $bak"
    fi
  fi

  mkdir -p "$dir"
  install -m "$mode" "$src" "$dst"
  echo "installed  $dst"
}

while read -r name dir mode dest <&3; do
  [ -n "$name" ] || continue
  install_one "$name" "$dir" "$mode" $dest
done 3<<EOF
$FILES
EOF

# name  destination dir  mode  [installed name]: the user's own files, which programs also
# write: installed only where there is none yet, never replaced
SEEDS="
access-broker/access.json $HOME/.claude-code 600 access.json
"

while read -r name dir mode dest <&3; do
  [ -n "$name" ] || continue
  dst="$dir/${dest:-$name}"
  if [ -e "$dst" ]; then
    echo "kept       $dst (yours)"
  else
    mkdir -p "$dir"
    install -m "$mode" "$SRC/$name" "$dst"
    echo "installed  $dst"
  fi
done 3<<EOF
$SEEDS
EOF

# name  directory: files an earlier version installed, no longer used
OBSOLETE="
claude-new            $BIN_DIR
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

# The desktop app: its installer asks per file like above; the app itself is downloaded
# only when the pinned version is not unpacked yet. A failure does not stop the rest.
echo
echo "=== Claude desktop app"
"$SRC/desktop/install-claude-desktop.sh" || echo "Warning: desktop app install failed" >&2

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
fi

echo
echo "Running AI-* sessions keep the old profile until restarted."

