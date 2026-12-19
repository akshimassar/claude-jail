"""The Claude desktop app (Anthropic's official .deb) for this user, without dpkg or root:
download the version pinned in desktop/version, check its SHA-256, and unpack only the app tree
(data.tar.xz: usr/lib/claude-desktop) into DEST/<version>. The .deb's maintainer scripts
(AppArmor profile, apt repo, GNOME search provider, MIME types) are not run, and setuid bits
are dropped (chrome-sandbox; the firejail profile disallows setuid anyway). DEST/current is a
symlink to the active version; the launcher runs current/claude-desktop. The previous version
is kept for rollback; older ones are removed after asking.
Its files (FILES) are installed like the others; see files.py. The profile uses non-local.net
and non-local6.net, which install-claude.sh installs.
bump() re-pins desktop/version (the working tree) from Anthropic's signed apt index, checked
against desktop/key.asc.
Before either, the packages the desktop part needs (PACKAGES) are checked and the missing ones
offered (packages.py)."""
from __future__ import annotations

import email.utils
import datetime
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import core
from .core import ask, header, say

DEST = os.environ.get("CLAUDE_DESKTOP_DIR", core.HOME + "/claude-desktop/install")
APP_HOME = core.HOME + "/claude-desktop/home"
APT_URL = "https://downloads.claude.ai/claude-desktop/apt/stable"
# Anthropic Claude Code Release Signing <security@anthropic.com>, as given in the official
# install docs (code.claude.com/docs/en/desktop-linux)
FINGERPRINT = "31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE"

# The shared skills (CLAUDE.md names two of them) and the independent reviewer agents some of them start
SKILLS = ["debug-in-steps", "brief-report", "human-readable", "structured-change",
          "intermediate-self-review", "independent-review", "self-improvement-review",
          "self-improvement-note", "reasoning-note", "autonomous-change", "deep-research", "pdf",
          "session-title", "layered-architecture", "ubiquitous-language",
          "architecture-review", "independent-reviewer-rules"]
REVIEW_FILES = ["extract.py", "find.js", "draft.js", "turns.py", "merge.py", "diffs.py", "applied.py"]

# The Arch packages the desktop part needs (see packages.py)
PACKAGES = ["xpra", "libarchive", "gnupg", "firejail", "socat", "xclip", "curl"]

# name (relative to the repository), destination dir, mode, installed name
FILES = [
    ("desktop/claude-desktop-launcher", core.BIN_DIR, 0o755, "claude-desktop"),
    ("desktop/claude-desktop-session", core.BIN_DIR, 0o755, "claude-desktop-session"),
    ("desktop/claude-desktop.profile", core.FJ_DIR, 0o644, "claude-desktop.profile"),
    ("desktop/xpra.conf", core.HOME + "/.config/xpra", 0o644, "xpra.conf"),
    ("CLAUDE.global.md", APP_HOME + "/.claude", 0o644, "CLAUDE.md"),
    ("desktop/CLAUDE.host.md", APP_HOME + "/.claude", 0o644, "CLAUDE.host.md"),
] + [(f"skills/{s}/SKILL.md", f"{APP_HOME}/.claude/skills/{s}", 0o644, "SKILL.md") for s in SKILLS] + [
    (f"skills/self-improvement-review/{f}", f"{APP_HOME}/.claude/skills/self-improvement-review", 0o644, f)
    for f in REVIEW_FILES
] + [
    (f"skills/session-title/{f}", f"{APP_HOME}/.claude/skills/session-title", 0o644, f)
    for f in ["set-title.sh", "NOTES.md"]
] + [
    ("agents/independent-reviewer.md", APP_HOME + "/.claude/agents", 0o644, "independent-reviewer.md"),
    ("agents/independent-reviewer-satellite.md", APP_HOME + "/.claude/agents", 0o644, "independent-reviewer-satellite.md"),
]

# name, directory: files an earlier version installed, no longer used
OBSOLETE = [
    ("SKILL.md", APP_HOME + "/.claude/skills/write-report"),
    ("SKILL.md", APP_HOME + "/.claude/skills/session-review"),
    ("extract.py", APP_HOME + "/.claude/skills/session-review"),
    ("find.js", APP_HOME + "/.claude/skills/session-review"),
    ("draft.js", APP_HOME + "/.claude/skills/session-review"),
    ("SKILL.md", APP_HOME + "/.claude/skills/autonomous"),
    ("SKILL.md", APP_HOME + "/.claude/skills/be-precise"),
    ("independent-code-review.md", APP_HOME + "/.claude/agents"),
]


def pin(tree, key):
    for line in Path(tree, "desktop/version").read_text().splitlines():
        if line.startswith(key + "="):
            return line[len(key) + 1:]
    return ""


def version_key(v):
    """sort -V, near enough for Debian versions"""
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", v)]


def pinned(tree):
    """(version, sha256) from desktop/version, checked"""
    version, sha256 = pin(tree, "version"), pin(tree, "sha256")
    if not re.fullmatch(r"[0-9.]+", version):
        raise RuntimeError(f"bad version '{version}' in desktop/version")
    if not re.fullmatch(r"[0-9a-f]{64}", sha256):
        raise RuntimeError("bad sha256 in desktop/version")
    return version, sha256


def older_versions(version):
    """The unpacked versions to offer for removal: all but VERSION and the newest other one"""
    if not os.path.isdir(DEST):
        return []
    others = [d.name for d in Path(DEST).iterdir()
              if d.is_dir() and not d.is_symlink() and not d.name.startswith(".")
              and d.name != version]
    return sorted(others, key=version_key)[:-1]


def ask_old_versions(plan, tree):
    """Ask about removing the versions older than the active one and its predecessor"""
    version, _ = pinned(tree)
    old = older_versions(version)
    if not old:
        return
    header(f"Claude desktop app: older versions {' '.join(old)}")
    if ask(f"Remove them from {DEST}? [Y/n]") != "y":
        return

    def remove():
        for d in old:
            shutil.rmtree(f"{DEST}/{d}")
            say(f"removed    {DEST}/{d}")
    plan.add(remove)


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def install_app(tree):
    """Download, check and unpack the pinned version unless it is there; make it current."""
    version, sha256 = pinned(tree)
    current = os.readlink(f"{DEST}/current") if os.path.islink(f"{DEST}/current") else ""
    say(f"installed  {current or 'none'}")
    say(f"pinned     {version}")
    os.makedirs(DEST, exist_ok=True)
    if not os.path.isdir(f"{DEST}/{version}"):
        with tempfile.TemporaryDirectory() as tmp:
            name = f"claude-desktop_{version}_amd64.deb"
            deb = f"{tmp}/{name}"
            url = f"{APT_URL}/pool/main/c/claude-desktop/{name}"
            say(f"download   {url}")
            subprocess.run(["curl", "-fL", "--progress-bar", "-o", deb, url], check=True)
            have = sha256_of(deb)
            if have != sha256:
                raise RuntimeError(f"SHA-256 of the .deb is {have}, desktop/version pins {sha256}")
            say(f"verified   sha256 {sha256}")
            # Unpack into a staging dir next to the target, so the final rename is atomic.
            stage = f"{DEST}/.staging-{version}"
            shutil.rmtree(stage, ignore_errors=True)
            os.mkdir(stage)
            data = subprocess.Popen(["bsdtar", "-xOf", deb, "data.tar.xz"], stdout=subprocess.PIPE)
            subprocess.run(["tar", "-xJ", "--no-same-owner", "-C", stage, "--strip-components=4",
                            "./usr/lib/claude-desktop"], stdin=data.stdout, check=True)
            data.stdout.close()
            if data.wait():
                raise RuntimeError("bsdtar could not read data.tar.xz from the .deb")
        for root, _, names in os.walk(stage):
            for n in names:
                p = os.path.join(root, n)
                if not os.path.islink(p) and core.file_mode(p) & 0o6000:
                    os.chmod(p, core.file_mode(p) & ~0o6000)
        if not os.access(f"{stage}/claude-desktop", os.X_OK):
            raise RuntimeError("no claude-desktop binary in the package")
        os.rename(stage, f"{DEST}/{version}")
        say(f"unpacked   {DEST}/{version}")
    if current != version:
        tmp_link = f"{DEST}/.current.new"
        if os.path.lexists(tmp_link):
            os.unlink(tmp_link)
        os.symlink(version, tmp_link)
        os.replace(tmp_link, f"{DEST}/current")
        say(f"current -> {version}" + (f" (was {current})" if current else ""))


def check_network_lists():
    for f in ("non-local.net", "non-local6.net"):
        if not os.path.isfile(f"{core.FJ_DIR}/{f}"):
            core.warn(f"Warning: {core.FJ_DIR}/{f} is missing; run install-claude.sh")


def bump(repo, tree):
    """Rewrite REPO/desktop/version to the newest version in the signed apt index"""
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GNUPGHOME=f"{tmp}/gnupg")
        os.mkdir(f"{tmp}/gnupg", 0o700)
        key = f"{tree}/desktop/key.asc"
        out = subprocess.run(["gpg", "--batch", "--quiet", "--show-keys", "--with-colons", key],
                             env=env, capture_output=True, text=True, check=True).stdout
        fprs = "\n".join(l.split(":")[9] for l in out.splitlines() if l.startswith("fpr:"))
        if fprs != FINGERPRINT:
            raise RuntimeError(f"key.asc fingerprint is '{fprs}', expected {FINGERPRINT}")
        subprocess.run(["gpg", "--batch", "--quiet", "--dearmor", "-o", f"{tmp}/key.gpg", key],
                       env=env, check=True)

        subprocess.run(["curl", "-fsS", "-o", f"{tmp}/InRelease", f"{APT_URL}/dists/stable/InRelease"],
                       check=True)
        if subprocess.run(["gpgv", "--keyring", f"{tmp}/key.gpg", "--output", f"{tmp}/Release",
                           f"{tmp}/InRelease"], env=env, capture_output=True).returncode:
            raise RuntimeError("InRelease signature does not verify against key.asc")
        release = Path(tmp, "Release").read_text()
        # A replayed old index would still carry a good signature; Valid-Until bounds that.
        m = re.search(r"^Valid-Until: (.*)$", release, re.M)
        until = m.group(1) if m else ""
        try:
            valid = email.utils.parsedate_to_datetime(until) > datetime.datetime.now(datetime.timezone.utc)
        except (TypeError, ValueError):
            valid = False
        if not valid:
            raise RuntimeError(f"signed index expired ({until})")

        subprocess.run(["curl", "-fsS", "-o", f"{tmp}/Packages",
                        f"{APT_URL}/dists/stable/main/binary-amd64/Packages"], check=True)
        want = ""
        in_sha256 = False
        for line in release.splitlines():
            if line.startswith("SHA256:"):
                in_sha256 = True
            elif not line.startswith(" "):
                in_sha256 = False
            elif in_sha256 and line.split()[2:3] == ["main/binary-amd64/Packages"]:
                want = line.split()[0]
        have = sha256_of(f"{tmp}/Packages")
        if not want or want != have:
            raise RuntimeError(f"Packages hash {have} does not match Release ({want})")

        # Newest claude-desktop stanza: version and SHA256
        found = []
        for stanza in Path(tmp, "Packages").read_text().split("\n\n"):
            fields = dict(re.findall(r"^([A-Za-z0-9-]+): (.*)$", stanza, re.M))
            if fields.get("Package") == "claude-desktop" and "Version" in fields and "SHA256" in fields:
                found.append((fields["Version"], fields["SHA256"]))
        if not found:
            raise RuntimeError("no claude-desktop package in the index")
        version, sha256 = max(found, key=lambda vs: version_key(vs[0]))

    say(f"pinned     {pin(tree, 'version')}")
    say(f"newest     {version} (index signed, valid until {until})")
    if version == pin(tree, "version"):
        say("Already pinned to the newest version.")
        return
    lines = Path(tree, "desktop/version").read_text().splitlines(keepends=True)
    lines = [f"version={version}\n" if l.startswith("version=") else
             f"sha256={sha256}\n" if l.startswith("sha256=") else l for l in lines]
    Path(repo, "desktop/version").write_text("".join(lines))
    say(f"updated    {repo}/desktop/version; commit it, then run without --bump")


def main(repo, tree, args):
    """install-claude-desktop.sh: [--bump]. First the packages (PACKAGES), in either mode.
    Without --bump: the app, its files and the obsolete ones, the files against the tree as last
    installed (the local branch installed, which install-claude.sh sets) when there is one."""
    from . import files, packages
    if args not in ([], ["--bump"]):
        core.warn("usage: install-claude-desktop.sh [--bump]")
        return 1
    if not packages.ensure(PACKAGES):
        return 1
    if args == ["--bump"]:
        bump(repo, tree)
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        old, from_ = None, core.installed_commit(tree)
        if from_:
            old = f"{tmp}/old"
            core.extract(tree, from_, old)

        def ask_phase():
            plan = core.Plan()
            files.ask_files(plan, FILES, tree, old, from_)
            core.ask_removals(plan, OBSOLETE)
            ask_old_versions(plan, tree)
            return plan

        def apply_phase(plan):
            install_app(tree)
            plan.apply()
            check_network_lists()
            core.prune_backups()
        return core.run(ask_phase, apply_phase, "files installed before stay installed")

