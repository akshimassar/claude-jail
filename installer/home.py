"""install-claude.sh: first the packages of the Claude Code part and the desktop part
(packages.CLAUDE_CODE, desktop.PACKAGES; see packages.py), then the files (FILES here and
desktop.FILES), the obsolete ones, the settings and the desktop app, from TREE, a fresh clone of
the repository REPO's main branch.
The files are sorted against the tree as last installed (the local branch installed) and asked
about (see files.py). A name ending in .in is a Jinja2 template, rendered before the questions
(render-template: ip("<host>") is the host's address, template-options.ini gives the variables),
in the commit installed and in the one installed last alike. Addresses looked up are saved in
hosts-cache.ini (untracked, in REPO) and used for a host that does not resolve (e.g. a printer
switched off); if the render fails (a host neither resolves nor is saved, a variable is missing),
that file is skipped.
Then the questions on the files no longer installed (OBSOLETE, desktop.OBSOLETE), the settings
(automode.json, permissions.json and settings.json, those that exist; see settings.py) and the
desktop app's old versions. Then everything is written, the desktop app installed (a failure
is a warning) and the local branch installed set to the commit installed from. Last, the running
Launchers are restarted, without asking (see launchers.py)."""
from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

from . import broker, core, desktop, files, launchers, packages, settings
from .core import header, say

B, F, H = core.BIN_DIR, core.FJ_DIR, core.HOME
SKILLS = H + "/.claude/skills"
# What only this host gets
LOCALHOST = "hosts/localhost"

# name, destination dir, mode, installed name (None: the last part of name)
FILES = [
    ("claude-launcher", B, 0o755, "claude"),
    ("launcher/instance_state.py", H + "/.claude-jail/launcher", 0o644, "instance_state.py"),
    ("claude-jail-wrapper", B, 0o755, "claude-bin"),
    (LOCALHOST + "/launcher.yaml", H + "/.claude-jail", 0o644, None),
    ("jail-bin/xclip-standin", H + "/.claude-jail/bin", 0o755, "xclip"),
    ("jail-bin/send-to-launcher", H + "/.claude-jail/bin", 0o755, None),
    ("claude-freeze", B, 0o755, None),
    (LOCALHOST + "/hass-curl", B, 0o755, None),
    (LOCALHOST + "/hass-grafana-curl", B, 0o755, None),
    (LOCALHOST + "/hass-sync", B, 0o755, None),
    (LOCALHOST + "/curl-bambulab", B, 0o755, None),
    (LOCALHOST + "/planka-curl", B, 0o755, None),
    ("claude-share", B, 0o755, None),
    ("claude-access", B, 0o755, None),
    (LOCALHOST + "/claude.profile.in", F, 0o644, "claude.profile"),
    (LOCALHOST + "/non-local.net", F, 0o644, None),
    (LOCALHOST + "/non-local-and-ha.net.in", F, 0o644, "non-local-and-ha.net"),
    (LOCALHOST + "/non-local6.net", F, 0o644, None),
    (LOCALHOST + "/dynamic-hosts", H + "/.config/claude-access", 0o644, None),
] + broker.FILES + [
    ("CLAUDE.global.md", H + "/.claude", 0o644, "CLAUDE.md"),
    (LOCALHOST + "/CLAUDE.host.md", H + "/.claude", 0o644, None),
    ("grafana-dashboard-rules.md", H + "/.claude", 0o644, None),
] + [
    (f"skills/{s}/SKILL.md", f"{SKILLS}/{s}", 0o644, "SKILL.md") for s in desktop.SKILLS
] + [
    (f"skills/self-improvement-review/{f}", SKILLS + "/self-improvement-review", 0o644, f)
    for f in desktop.REVIEW_FILES
] + [
    (f"skills/session-title/{f}", SKILLS + "/session-title", 0o644, f) for f in ["set-title.sh", "NOTES.md"]
] + [
    (f"home-skills/{s}/SKILL.md", f"{SKILLS}/{s}", 0o644, "SKILL.md")
    for s in ["bambulab-printers", "planka", "home-assistant"]
] + [
    ("agents/hass-reviewer.md", H + "/.claude/agents", 0o644, "hass-reviewer.md"),
    ("agents/independent-reviewer.md", H + "/.claude/agents", 0o644, "independent-reviewer.md"),
    ("agents/independent-reviewer-satellite.md", H + "/.claude/agents", 0o644, "independent-reviewer-satellite.md"),
]

# name, directory: files an earlier version installed, no longer used
OBSOLETE = [
    ("claude-new", B),
    ("statusline-command.sh", H + "/.claude"),
    ("SKILL.md", SKILLS + "/change-workflow"),
    ("SKILL.md", SKILLS + "/write-report"),
    ("SKILL.md", SKILLS + "/session-review"),
    ("extract.py", SKILLS + "/session-review"),
    ("find.js", SKILLS + "/session-review"),
    ("draft.js", SKILLS + "/session-review"),
    ("SKILL.md", SKILLS + "/autonomous"),
    ("SKILL.md", SKILLS + "/be-precise"),
    ("independent-code-review.md", H + "/.claude/agents"),
]


def prepare(repo, tree, quiet):
    """Render the templates in TREE, wherever they are in it. Errors are shown unless QUIET (for the tree as last
    installed)."""
    err = subprocess.DEVNULL if quiet else None
    for template in sorted(Path(tree).rglob("*.in")):
        subprocess.run([f"{tree}/render-template", "--hosts-cache", f"{repo}/hosts-cache.ini",
                        str(template), str(template)[:-3]], stderr=err)


def record(repo, tree):
    """Set the local branch installed to TREE's HEAD. Written as its ref file, without running
    git in REPO (see install-claude.sh): by rename, so a symlink planted there is replaced, not
    followed; skipped when a directory on the way is a symlink."""
    heads = f"{repo}/.git/refs/heads"
    if any(os.path.islink(p) for p in (f"{repo}/.git", f"{repo}/.git/refs", heads)) or not os.path.isdir(heads):
        core.warn(f"Warning: {heads} is a symlink or missing; branch installed not updated")
        return
    fd, tmp = tempfile.mkstemp(prefix=".installed.", dir=heads)
    with os.fdopen(fd, "w") as f:
        f.write(core.git(tree, "rev-parse", "HEAD") + "\n")
    os.replace(tmp, f"{heads}/installed")
    say(f"branch     installed = {core.git(tree, 'log', '--oneline', '-1')}")


def main(repo, tree):
    say(f"installing {core.git(tree, 'log', '--oneline', '-1', '--decorate')}")
    if not packages.ensure(packages.combine(packages.CLAUDE_CODE, desktop.PACKAGES)):
        return 1
    table = FILES + desktop.FILES
    prepare(repo, tree, quiet=False)
    rules = [f"{tree}/{LOCALHOST}/{f}" for f in ("automode.json", "permissions.json", "settings.json")
             if os.path.isfile(f"{tree}/{LOCALHOST}/{f}")]
    with tempfile.TemporaryDirectory() as tmp:
        # The tree as last installed, to tell the files updated since then from those changed
        # outside the repo; without it, every file that differs counts as updated.
        old, from_ = None, core.installed_commit(tree)
        if from_:
            old = f"{tmp}/old"
            core.extract(tree, from_, old)
            prepare(repo, old, quiet=True)

        def ask_phase():
            plan = core.Plan()
            files.ask_files(plan, table, tree, old, from_)
            core.ask_removals(plan, OBSOLETE + desktop.OBSOLETE)
            if rules:
                say()
                settings.ask_settings(plan, rules)
            desktop.ask_old_versions(plan, tree)
            return plan

        def apply_phase(plan):
            plan.apply()
            core.prune_backups()
            desktop.check_network_lists()
            header("Claude desktop app")
            try:
                desktop.install_app(tree)
            except (OSError, RuntimeError, subprocess.CalledProcessError) as e:
                core.warn(f"Warning: desktop app install failed: {e}")
            say()
            record(repo, tree)

        stays = f" (stays at {core.git(tree, 'log', '--oneline', '-1', from_)})" if from_ else ""
        status = core.run(ask_phase, apply_phase,
                          f"branch installed not updated{stays}; files installed before stay installed")
    if status == 0:
        launchers.restart_running()
    return status
