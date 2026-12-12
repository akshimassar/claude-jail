#!/bin/bash
# Install the Claude desktop app (Anthropic's official .deb) for this user, without dpkg or root:
# download the version pinned in desktop/version, check its SHA-256, and unpack only the app
# tree (data.tar.xz: usr/lib/claude-desktop) into $DEST/<version>. The .deb's maintainer
# scripts (AppArmor profile, apt repo, GNOME search provider, MIME types) are not run, and
# setuid bits are dropped (chrome-sandbox; the firejail profile disallows setuid anyway).
# $DEST/current is a symlink to the active version; the launcher runs current/claude-desktop.
# The previous version is kept for rollback; older ones are removed after asking.
# Then installs the launcher (claude-desktop), the in-jail script (claude-desktop-session), the
# firejail profile (claude-desktop.profile), ~/.config/xpra/xpra.conf and the app's global
# CLAUDE.md (~/claude-desktop/home/.claude/CLAUDE.md: the sections of claude-global.md before its
# "# Environment", then desktop/claude-desktop-global.md), the shared skills and the
# independent-code-review agent (into the app's own ~/.claude) like install-claude.sh does: a colored diff against
# the installed copy, ask, back up (commands into $BIN_DIR/backup, removed after 14 days).
# Files no longer installed (OBSOLETE) are removed after asking, kept as a backup.
# The profile uses non-local.net and non-local6.net, which install-claude.sh installs.
#
# Reads desktop/version and desktop/key.asc from the main branch of this repository, like
# install-claude.sh; uncommitted changes are not used.
#
#   install-claude-desktop.sh          install the pinned version (no-op if already current)
#   install-claude-desktop.sh --bump   verify Anthropic's signed apt index with key.asc and
#                                      rewrite desktop/version (working tree) to its newest
#                                      version; commit, then install
#
# Env: CLAUDE_DESKTOP_DIR (default ~/claude-desktop/install), CLAUDE_BIN_DIR (default
#      ~/local/bin), CLAUDE_FIREJAIL_DIR (default ~/.config/firejail)
set -eu

REPO="$(cd "$(dirname "$0")/.." && pwd -P)"
DEST="${CLAUDE_DESKTOP_DIR:-$HOME/claude-desktop/install}"
BIN_DIR="${CLAUDE_BIN_DIR:-$HOME/local/bin}"
FJ_DIR="${CLAUDE_FIREJAIL_DIR:-$HOME/.config/firejail}"
STAMP="$(date +%Y%m%d-%H%M%S)"
APT_URL="https://downloads.claude.ai/claude-desktop/apt/stable"
# Anthropic Claude Code Release Signing <security@anthropic.com>, as given in the official
# install docs (code.claude.com/docs/en/desktop-linux)
FINGERPRINT="31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE"

# Fresh clone instead of reading REPO: REPO is writable from the sandbox, and its .git config
# or attributes (hooks, fsmonitor, filters) could run commands here.
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
git clone -q --branch main --single-branch "file://$REPO" "$TMP/src"
SRC="$TMP/src/desktop"
echo "using      $(git -C "$TMP/src" log --oneline -1)"

die() { echo "Error: $*" >&2; exit 1; }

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

ask() {
  printf '%s [y/N] ' "$1"
  read -r answer || answer=n
  case "$answer" in y|Y) return 0 ;; *) return 1 ;; esac
}

pin() { sed -n "s/^$1=//p" "$SRC/version"; }

bump() {
  export GNUPGHOME="$TMP/gnupg"
  mkdir -m 700 "$GNUPGHOME"
  fprs="$(gpg --batch --quiet --show-keys --with-colons "$SRC/key.asc" | awk -F: '$1=="fpr"{print $10}')"
  [ "$fprs" = "$FINGERPRINT" ] || die "key.asc fingerprint is '$fprs', expected $FINGERPRINT"
  gpg --batch --quiet --dearmor -o "$TMP/key.gpg" "$SRC/key.asc"

  curl -fsS -o "$TMP/InRelease" "$APT_URL/dists/stable/InRelease"
  gpgv --keyring "$TMP/key.gpg" --output "$TMP/Release" "$TMP/InRelease" 2>/dev/null \
    || die "InRelease signature does not verify against key.asc"
  # A replayed old index would still carry a good signature; Valid-Until bounds that.
  until="$(sed -n 's/^Valid-Until: //p' "$TMP/Release")"
  [ "$(date -d "$until" +%s)" -gt "$(date +%s)" ] || die "signed index expired ($until)"

  curl -fsS -o "$TMP/Packages" "$APT_URL/dists/stable/main/binary-amd64/Packages"
  want="$(awk '/^SHA256:/{f=1;next} /^[^ ]/{f=0} f && $3=="main/binary-amd64/Packages"{print $1}' \
    "$TMP/Release")"
  have="$(sha256sum "$TMP/Packages" | cut -d' ' -f1)"
  [ -n "$want" ] && [ "$want" = "$have" ] || die "Packages hash $have does not match Release ($want)"

  # Newest claude-desktop stanza: version and SHA256
  read -r version sha256 < <(awk -v RS= '/(^|\n)Package: claude-desktop(\n|$)/' "$TMP/Packages" \
    | awk '/^Version: /{v=$2} /^SHA256: /{print v, $2}' | sort -V | tail -n 1)
  [ -n "${version:-}" ] && [ -n "${sha256:-}" ] || die "no claude-desktop package in the index"

  echo "pinned     $(pin version)"
  echo "newest     $version (index signed, valid until $until)"
  [ "$version" != "$(pin version)" ] || { echo "Already pinned to the newest version."; return 0; }
  sed -e "s/^version=.*/version=$version/" -e "s/^sha256=.*/sha256=$sha256/" "$SRC/version" \
    > "$REPO/desktop/version"
  echo "updated    $REPO/desktop/version; commit it, then run without --bump"
}

install_app() {
  version="$(pin version)"
  sha256="$(pin sha256)"
  case "$version" in ''|*[!0-9.]*) die "bad version '$version' in desktop/version" ;; esac
  case "$sha256" in *[!0-9a-f]*) die "bad sha256 in desktop/version" ;; esac
  [ ${#sha256} -eq 64 ] || die "bad sha256 in desktop/version"

  current="$(readlink "$DEST/current" 2>/dev/null || true)"
  echo "installed  ${current:-none}"
  echo "pinned     $version"
  mkdir -p "$DEST"

  if [ ! -d "$DEST/$version" ]; then
    deb="$TMP/claude-desktop_${version}_amd64.deb"
    echo "download   $APT_URL/pool/main/c/claude-desktop/${deb##*/}"
    curl -fL --progress-bar -o "$deb" "$APT_URL/pool/main/c/claude-desktop/${deb##*/}"
    have="$(sha256sum "$deb" | cut -d' ' -f1)"
    [ "$have" = "$sha256" ] || die "SHA-256 of the .deb is $have, desktop/version pins $sha256"
    echo "verified   sha256 $sha256"

    # Unpack into a staging dir next to the target, so the final rename is atomic.
    stage="$DEST/.staging-$version"
    rm -rf "$stage"
    mkdir "$stage"
    bsdtar -xOf "$deb" data.tar.xz \
      | tar -xJ --no-same-owner -C "$stage" --strip-components=4 ./usr/lib/claude-desktop
    find "$stage" -perm /6000 -type f -exec chmod ug-s {} +
    [ -z "$(find "$stage" -perm /6000 -type f)" ] || die "setuid/setgid files left in $stage"
    [ -x "$stage/claude-desktop" ] || die "no claude-desktop binary in the package"
    mv -T "$stage" "$DEST/$version"
    echo "unpacked   $DEST/$version"
  fi

  if [ "$current" != "$version" ]; then
    ln -sfn "$version" "$DEST/.current.new"
    mv -T "$DEST/.current.new" "$DEST/current"
    echo "current -> $version${current:+ (was $current)}"
  fi

  # Keep the active version and the newest other one (for rollback); offer to remove the rest.
  others=()
  for d in "$DEST"/*/; do
    d="$(basename "$d")"
    [ "$d" = "$version" ] || [ "$d" = current ] || others+=("$d")
  done
  old=()
  if [ ${#others[@]} -gt 1 ]; then
    mapfile -t old < <(printf '%s\n' "${others[@]}" | sort -V | head -n -1)
  fi
  if [ ${#old[@]} -gt 0 ]; then
    echo "older versions: ${old[*]}"
    if ask "Remove them from $DEST?"; then
      for d in "${old[@]}"; do rm -rf "${DEST:?}/$d"; echo "removed    $DEST/$d"; done
    fi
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

# Same as install_one in install-claude.sh
install_file() {
  name="$1"; dir="$2"; mode="$3"; dest="${4:-$1}"
  src="$SRC/$name"; dst="$dir/$dest"
  [ -f "$src" ] || die "missing $src"
  if [ -e "$dst" ]; then
    cmp -s "$src" "$dst" && [ "$(stat -c %a "$dst")" = "$mode" ] && { echo "unchanged  $dst"; return 0; }
    old="$dst"
  else
    old=/dev/null
  fi
  if ! cmp -s "$src" "$old"; then
    echo
    echo "=== $dst"
    show_diff "$dst" "desktop/$name" "$old" "$src"
    echo
    ask "Replace $dst?" || { echo "skipped    $dst"; return 0; }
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

# name  directory: files an earlier version installed, no longer used
OBSOLETE="
SKILL.md              $HOME/claude-desktop/home/.claude/skills/write-report
SKILL.md              $HOME/claude-desktop/home/.claude/skills/session-review
extract.py            $HOME/claude-desktop/home/.claude/skills/session-review
find.js               $HOME/claude-desktop/home/.claude/skills/session-review
draft.js              $HOME/claude-desktop/home/.claude/skills/session-review
"

# Same as remove_one in install-claude.sh
remove_file() {
  dst="$2/$1"
  [ -e "$dst" ] || return 0
  echo
  ask "Remove $dst (no longer installed)?" || { echo "kept       $dst"; return 0; }
  bak="$(backup_path "$dst")"
  mv "$dst" "$bak"
  chmod a-x "$bak"
  echo "removed    $dst (backup $bak)"
}

install_files() {
  # The working agreements and response rules are shared with the CLI sandboxes; the
  # environment part is the desktop's own.
  { awk '/^# Environment$/{exit} {print}' "$SRC/../claude-global.md"
    cat "$SRC/claude-desktop-global.md"; } > "$SRC/CLAUDE.md"
  echo
  install_file claude-desktop          "$BIN_DIR" 755
  install_file claude-desktop-session  "$BIN_DIR" 755
  install_file claude-desktop.profile  "$FJ_DIR"  644
  install_file xpra.conf               "$HOME/.config/xpra" 644
  install_file CLAUDE.md               "$HOME/claude-desktop/home/.claude" 644
  # The shared skills (CLAUDE.md names two of them) and the review agent two of them start.
  for s in debug-in-steps be-precise brief-report human-readable structured-change \
           intermediate-self-review independent-review self-improvement-review \
           self-improvement-note reasoning-note; do
    install_file "../skills/$s/SKILL.md" "$HOME/claude-desktop/home/.claude/skills/$s" 644 SKILL.md
  done
  for f in extract.py find.js draft.js; do
    install_file "../skills/self-improvement-review/$f" "$HOME/claude-desktop/home/.claude/skills/self-improvement-review" 644 "$f"
  done
  install_file ../agents/independent-code-review.md "$HOME/claude-desktop/home/.claude/agents" 644 \
    independent-code-review.md
  while read -r name dir <&3; do
    [ -n "$name" ] || continue
    remove_file "$name" "$dir"
  done 3<<EOF
$OBSOLETE
EOF
  for f in non-local.net non-local6.net; do
    [ -f "$FJ_DIR/$f" ] || echo "Warning: $FJ_DIR/$f is missing; run install-claude.sh" >&2
  done
}

case "${1:-}" in
  --bump) bump ;;
  "") install_app; install_files; prune_backups ;;
  *) die "usage: $0 [--bump]" ;;
esac
