"""Diffs between trees of rules, for merge.py and applied.py: the files that differ, a draft's
unified diff, and the lines new against an older version of a file, or gone from it."""

import difflib
import filecmp
import os
import subprocess
import sys


def files_of(root):
    out = set()
    for d, _, names in os.walk(root):
        for n in names:
            out.add(os.path.relpath(os.path.join(d, n), root))
    return out


def read_lines(path):
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as f:
        return f.read().splitlines(keepends=True)


def changed_files(a, b):
    """The files that differ between the trees a and b, relative to them."""
    return sorted(f for f in files_of(a) | files_of(b)
                  if not (os.path.isfile(os.path.join(a, f)) and os.path.isfile(os.path.join(b, f))
                          and filecmp.cmp(os.path.join(a, f), os.path.join(b, f), shallow=False)))


def draft_diff(base, draft):
    """The draft's changes as a unified diff, its file names a/<file> and b/<file>."""
    out = []
    for f in changed_files(base, draft):
        r = subprocess.run(["diff", "-uN", "--label", f"a/{f}", "--label", f"b/{f}",
                            os.path.join(base, f), os.path.join(draft, f)],
                           capture_output=True, text=True)
        if r.returncode > 1:
            sys.exit(f"diff failed on {f}: {r.stderr}")
        out.append(r.stdout)
    return "".join(out)


def new_lines(old, new):
    """The indices of the lines of new that are not in old (inserted or replaced)."""
    out = set()
    for tag, _, _, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag in ("insert", "replace"):
            out.update(range(j1, j2))
    return out


def old_lines(old, new):
    """The indices of the lines of old that are not in new (removed or replaced)."""
    out = set()
    for tag, i1, i2, _, _ in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag in ("delete", "replace"):
            out.update(range(i1, i2))
    return out
