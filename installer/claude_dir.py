"""What goes into a .claude directory: the global CLAUDE.md, and a host's skills and agents. Which
those are is said by the host's directory alone: each skill is a directory in its skills/, each
agent a file in its agents/. One that several hosts get is in the root's skills/ or agents/, and
each of these hosts has a link to it."""
from __future__ import annotations

import os
from pathlib import Path

# Files and directories in a skill's directory that are not part of it: they are for working on it
NOT_INSTALLED = {"CLAUDE.md", "tests", "__pycache__"}


def check_links(tree):
    """Refuse a link in TREE that leads out of it: the sandbox can write to the repository, and
    the file such a link leads to would be copied to where the sandbox can read it."""
    root = Path(tree).resolve()
    for directory, dirs, names in os.walk(root):
        if ".git" in dirs:
            dirs.remove(".git")
        for p in (Path(directory, n) for n in dirs + names):
            if p.is_symlink() and not (p.exists() and p.resolve().is_relative_to(root)):
                raise RuntimeError(f"{p.relative_to(root)} is a link to {os.readlink(p)}, "
                                   "which is missing or outside the repository")


def global_file(claude_dir):
    return [("CLAUDE.global.md", claude_dir, 0o644, "CLAUDE.md")]


def host_files(tree, host_dir, claude_dir):
    """The table entries (see files.py) of the skills and agents of HOST_DIR (in TREE). Linked
    files have the name of the file itself, which git knows them by."""
    root = Path(tree).resolve()
    host = root / host_dir
    table = []

    def add(path, directory):
        table.append((str(path.resolve().relative_to(root)), directory, 0o644, path.name))

    for skill in sorted((host / "skills").iterdir()):
        if not (skill / "SKILL.md").is_file():
            raise RuntimeError(f"{skill.relative_to(root)} has no SKILL.md")
        for directory, dirs, names in os.walk(skill):
            dirs[:] = sorted(set(dirs) - NOT_INSTALLED)
            for name in sorted(set(names) - NOT_INSTALLED):
                add(Path(directory, name),
                    os.path.join(claude_dir, "skills", os.path.relpath(directory, host / "skills")))
    for agent in sorted((host / "agents").glob("*.md")):
        add(agent, f"{claude_dir}/agents")
    return table


def obsolete(claude_dir):
    """(name, directory) of the files an earlier version installed, no longer used"""
    skills = claude_dir + "/skills"
    return [
        ("SKILL.md", skills + "/change-workflow"),
        ("SKILL.md", skills + "/write-report"),
        ("SKILL.md", skills + "/session-review"),
        ("extract.py", skills + "/session-review"),
        ("find.js", skills + "/session-review"),
        ("draft.js", skills + "/session-review"),
        ("SKILL.md", skills + "/autonomous"),
        ("SKILL.md", skills + "/be-precise"),
        ("independent-code-review.md", claude_dir + "/agents"),
    ]
