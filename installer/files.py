"""The files of a table, sorted against the tree as last installed and asked about.

A table entry is (name, destination dir, mode, installed name); None as the installed name: the
last part of name, without the directories before it. A name ending
in .in is a template the caller has rendered: its rendered copy (the name without .in) is
installed; when that is missing (the render failed), the file is skipped.
OLD is the same tree as of commit FROM, the one installed last (rendered alike), and TREE a git
clone checked out at the commit being installed. A file renamed since FROM is compared with
OLD's copy under its old name (git's rename detection), and its old name is given to git log
too. Each file then is one of:
- unchanged (the installed copy is TREE's, mode too): not shown;
- updated (the installed copy is OLD's, or both are missing, or only the mode differs): all
  shown together as git log FROM..HEAD over their names followed by git diff --stat FROM HEAD
  (only the latter when FROM is not an ancestor), files no commit covers (generated, mode only)
  as a line each, under one question, whose d shows their diffs;
- changed outside the repo (any other): a question of its own each, whose d shows its diff.
Declining a question (N, Enter, end of input) stops the install (core.Declined).
Without OLD, every file that differs is updated, shown with its line counts.
An installed copy is backed up before it is replaced (core.install_file)."""
from __future__ import annotations

import difflib
import os
import subprocess
from pathlib import Path

from . import core
from .core import ask, header, say, show_path


def strip_in(name):
    return name[:-3] if name.endswith(".in") else name


def line_counts(old, new):
    """(added, removed) lines from OLD to NEW (paths; a missing OLD counts as empty)"""
    def lines(p):
        try:
            return Path(p).read_text(errors="replace").splitlines()
        except OSError:
            return []
    added = removed = 0
    for line in difflib.unified_diff(lines(old), lines(new), lineterm="", n=0):
        if line.startswith(("+++", "---")):
            continue
        added += line.startswith("+")
        removed += line.startswith("-")
    return added, removed


def stat_line(dst, src, mode):
    """" DST | +added -removed", "(new)" or the mode change"""
    if os.path.exists(dst) and core.same_content(dst, src):
        change = core.mode_change(dst, mode)
    else:
        added, removed = line_counts(dst, src)
        change = f"+{added} -{removed}"
        if not os.path.exists(dst):
            change += " (new)"
        m = core.mode_change(dst, mode)
        if m:
            change += f" ({m})"
    return f" {show_path(dst)} | {change}"


class File:
    def __init__(self, name, src, dst, mode):
        self.name, self.src, self.dst, self.mode = name, src, dst, mode


def sort(table, tree, old=None, from_=None):
    """The files of TABLE as (updated, changed outside the repo), and the old names of those
    renamed since FROM_, by their new names. Unchanged files are left out."""
    was = {}
    if old:
        for line in core.git(tree, "diff", "-M", "--name-status", "--diff-filter=R",
                             from_, "HEAD").splitlines():
            _, before, after = line.split("\t")
            was[after] = before
    updated, changed = [], []
    for name, directory, mode, dest in table:
        src = f"{tree}/{strip_in(name)}"
        dst = f"{directory}/{dest or os.path.basename(name)}"
        if not os.path.isfile(src):
            if not name.endswith(".in"):
                raise RuntimeError(f"Missing {src}")
            say(f"skipped    {show_path(dst)} (template not rendered)")
            continue
        exists = os.path.exists(dst)
        if exists and core.same_content(src, dst) and core.file_mode(dst) == mode:
            continue
        old_copy = f"{old}/{strip_in(was.get(name, name))}" if old else None
        f = File(name, src, dst, mode)
        if (not old or (exists and core.same_content(src, dst))
                or (not exists and not os.path.exists(old_copy))
                or (os.path.isfile(dst) and os.path.isfile(old_copy)
                    and core.same_content(dst, old_copy))):
            updated.append(f)
        else:
            changed.append(f)
    return updated, changed, was


def show_updated(updated, tree, old, from_, was):
    """The updated files: the commits that change them, the rest as a line each"""
    # The names for git: the files' own and, for those renamed, their old ones
    paths = [f.name for f in updated] + [was[f.name] for f in updated if f.name in was]
    covered = []
    if old:
        covered = core.git(tree, "diff", "--name-only", from_, "HEAD", "--", *paths).splitlines()
    if not old:
        header("Files that differ from their installed copies")
    elif not covered:
        header("Files to install")
    else:
        ancestor = subprocess.run(["git", "-C", str(tree), "merge-base", "--is-ancestor", from_, "HEAD"],
                                  capture_output=True).returncode == 0
        if ancestor:
            header("Commits since the last install that change the files it installs")
            subprocess.run(["git", "-C", str(tree), "log", f"{from_}..HEAD", "--", *paths])
            core.other_output()
            header("The files they change")
        else:
            short = core.git(tree, "rev-parse", "--short", from_)
            header(f"Changes since the last install ({short}, not an ancestor of this commit)")
        subprocess.run(["git", "-C", str(tree), "diff", "--stat", from_, "HEAD", "--", *paths])
        core.other_output()
    # The log covers a file it names whose content changes.
    others = [stat_line(f.dst, f.src, f.mode) for f in updated
              if not (f.name in covered and not core.same_content(f.src, f.dst))]
    if others:
        if covered:
            say("Also:")
        for line in others:
            say(line)


def ask_files(plan, table, tree, old=None, from_=None):
    """Ask about the files of TABLE (see the module's doc); add the installs to PLAN."""
    updated, changed, was = sort(table, tree, old, from_)
    if updated:
        show_updated(updated, tree, old, from_, was)
        n = f"{len(updated)} files" if len(updated) > 1 else "1 file"
        while True:
            answer = ask(f"Install {n}? [Y/n/d=show the diffs]")
            if answer == "d":
                for f in updated:
                    m = core.mode_change(f.dst, f.mode)
                    header(f"{show_path(f.dst)}" + (f" ({m})" if m else ""))
                    if not (os.path.exists(f.dst) and core.same_content(f.dst, f.src)):
                        core.show_diff(f.dst, f.name, f.dst, f.src)
            elif answer == "y":
                def install(updated=updated, n=n):
                    for f in updated:
                        core.install_file(f.src, f.dst, f.mode)
                    say(f"installed  {n} (replaced ones backed up as *.bak.{core.STAMP})")
                plan.add(install)
                break
            else:
                raise core.Declined(n)
    for f in changed:
        dst = show_path(f.dst)
        header(f"{dst} (from {f.name}): changed outside the repo since the last install")
        while True:
            answer = ask(f"Replace {dst} with {f.name}? [Y/n/d=show the diff]")
            if answer == "d":
                core.show_diff(f.dst, f.name, f.dst, f.src)
            elif answer == "y":
                def replace(f=f, dst=dst):
                    core.install_file(f.src, f.dst, f.mode)
                    say(f"installed  {dst}")
                plan.add(replace)
                break
            else:
                raise core.Declined(dst)
