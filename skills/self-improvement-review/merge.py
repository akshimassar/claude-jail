#!/usr/bin/env python3
"""Merge draft.js's drafts with diff and patch, and find or undo the hunks of the trim.

Usage:
  merge.py merge BASE WORK ID...    build WORK/merged from BASE and the drafts WORK/drafts/ID
  merge.py trim BASE WORK ID...     the hunks the trim made from WORK/merged to WORK/rules
  merge.py rollback BASE WORK [--drafts ID...] [--undo ID...]
                                    undo the trim's hunks of the briefs ID in WORK/rules
  merge.py untrim BASE WORK         remove WORK/rules, after a trim that failed

Each prints a JSON object on stdout, with "lines": the lines of the global rules (CLAUDE.md)
in BASE, WORK/merged and WORK/rules, where they exist.

merge: copies BASE to WORK/merged (replacing it, and removing a WORK/rules trimmed from an
earlier one) and applies each draft's diff against BASE (diff -uN, per file), in the order
given, with patch --fuzz=0 --forward. A hunk applies where its context lines are all there
unchanged, also at an offset (lines added or removed above it); one whose context the drafts
before it changed is not applied but saved to WORK/merge/ID.rej, for an agent to resolve.
--forward takes a hunk whose change is already there (an earlier draft made the same change)
for an applied patch and skips the whole file: all of that draft's hunks in the file are
rejected, the identical one too. Prints {applied: [ID], conflicts: [{id, rejects, files}],
lines}.

trim: the trim's hunks per file (difflib, no context), each with the briefs ID whose drafted
lines it changes: a line of WORK/merged that is new against BASE and new in that brief's draft
too. touched: the briefs with a hunk. unowned: the hunks with no brief, which change lines of
BASE (or of a conflict's resolution) only; no brief's test is sure to reach them. Prints {files,
touched, unowned, hunks: [{file, merged: [from, to], rules: [from, to], briefs}], lines}.

rollback: rewrites WORK/rules with the trim's hunks of each brief in --undo put back as in
WORK/merged. --drafts are all merged briefs, as for trim. Prints {undone: [{file, merged, rules, briefs}], lines}.

untrim: removes WORK/rules, so a trim that failed half-way (or whose hunks could not be listed)
is not taken for the result; WORK/merged is. Prints {removed: whether there was one, lines}.
"""

import difflib
import filecmp
import json
import os
import re
import shutil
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


def lines_count(base, work):
    out = {}
    for name, d in (("base", base), ("merged", os.path.join(work, "merged")),
                    ("rules", os.path.join(work, "rules"))):
        f = os.path.join(d, "CLAUDE.md")
        if os.path.isfile(f):
            out[name] = len(read_lines(f))
    return out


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


def merge(base, work, ids):
    merged = os.path.join(work, "merged")
    rej_dir = os.path.join(work, "merge")
    shutil.rmtree(merged, ignore_errors=True)
    shutil.rmtree(os.path.join(work, "rules"), ignore_errors=True)
    shutil.copytree(base, merged)
    shutil.rmtree(rej_dir, ignore_errors=True)
    os.makedirs(rej_dir)
    applied, conflicts = [], []
    for i in ids:
        diff = draft_diff(base, os.path.join(work, "drafts", i))
        if not diff:
            applied.append(i)
            continue
        rej = os.path.join(rej_dir, f"{i}.rej")
        r = subprocess.run(["patch", "-p1", "-d", merged, "--fuzz=0", "--forward",
                            "--no-backup-if-mismatch", "--quoting-style=literal", "-r", rej],
                           input=diff, capture_output=True, text=True)
        if r.returncode > 1:
            sys.exit(f"patch failed on {i}: {r.stdout}{r.stderr}")
        # patch names the file before its failed hunks: "patching file F", then "... FAILED".
        files, current = [], None
        for line in r.stdout.splitlines():
            m = re.match(r"patching file (.*)", line)
            if m:
                current = m.group(1)
            elif "FAILED" in line and current and current not in files:
                files.append(current)
        if r.returncode == 0:
            if os.path.isfile(rej) and not os.path.getsize(rej):
                os.remove(rej)
            applied.append(i)
        else:
            conflicts.append({"id": i, "rejects": rej, "files": files})
    return {"applied": applied, "conflicts": conflicts, "lines": lines_count(base, work)}


def new_lines(old, new):
    """The indices of the lines of new that are not in old (inserted or replaced)."""
    out = set()
    for tag, _, _, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag in ("insert", "replace"):
            out.update(range(j1, j2))
    return out


def trim_hunks(base, work, ids):
    merged, rules = os.path.join(work, "merged"), os.path.join(work, "rules")
    files = changed_files(merged, rules)
    hunks = []
    for f in files:
        b, m, r = (read_lines(os.path.join(d, f)) for d in (base, merged, rules))
        new_in_merged = new_lines(b, m)
        # A brief owns the lines of merged that are new against base and new in its draft too.
        owner = {}
        for i in ids:
            d = read_lines(os.path.join(work, "drafts", i, f))
            drafted = {d[k] for k in new_lines(b, d)}
            for k in new_in_merged:
                if m[k] in drafted:
                    owner.setdefault(k, []).append(i)
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, m, r, autojunk=False).get_opcodes():
            if tag == "equal":
                continue
            # A pure insertion changes no line: it belongs to the lines around it.
            near = range(i1, i2) if i2 > i1 else range(max(i1 - 1, 0), i1 + 1)
            briefs = sorted({o for k in near for o in owner.get(k, [])}, key=ids.index)
            hunks.append({"file": f, "merged": [i1, i2], "rules": [j1, j2], "briefs": briefs})
    touched = [i for i in ids if any(i in h["briefs"] for h in hunks)]
    unowned = [h for h in hunks if not h["briefs"]]
    return {"files": files, "touched": touched, "unowned": unowned, "hunks": hunks,
            "lines": lines_count(base, work)}


def rollback(base, work, ids, undo):
    t = trim_hunks(base, work, ids)
    chosen = []
    for u in undo:
        own = [h for h in t["hunks"] if u in h["briefs"]]
        chosen += [h for h in own if h not in chosen]
    for f in sorted({h["file"] for h in chosen}):
        m = read_lines(os.path.join(work, "merged", f))
        r = read_lines(os.path.join(work, "rules", f))
        # From the end, so the earlier hunks' positions stay valid.
        for h in sorted((h for h in chosen if h["file"] == f), key=lambda h: -h["rules"][0]):
            r[h["rules"][0]:h["rules"][1]] = m[h["merged"][0]:h["merged"][1]]
        path = os.path.join(work, "rules", f)
        if r or os.path.isfile(os.path.join(work, "merged", f)):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.writelines(r)
    return {"undone": chosen, "lines": lines_count(base, work)}


def untrim(base, work):
    rules = os.path.join(work, "rules")
    there = os.path.isdir(rules)
    shutil.rmtree(rules, ignore_errors=True)
    return {"removed": there, "lines": lines_count(base, work)}


def main():
    a = sys.argv[1:]
    if len(a) < 3 or a[0] not in ("merge", "trim", "rollback", "untrim"):
        sys.exit(__doc__)
    cmd, base, work, rest = a[0], a[1], a[2], a[3:]
    if cmd == "merge":
        out = merge(base, work, rest)
    elif cmd == "trim":
        out = trim_hunks(base, work, rest)
    elif cmd == "untrim" and not rest:
        out = untrim(base, work)
    elif cmd == "untrim":
        sys.exit(__doc__)
    else:
        ids, undo, cur = [], [], None
        for x in rest:
            if x in ("--drafts", "--undo"):
                cur = ids if x == "--drafts" else undo
            elif cur is None:
                sys.exit(__doc__)
            else:
                cur.append(x)
        out = rollback(base, work, ids, undo)
    json.dump(out, sys.stdout, indent=1, ensure_ascii=False)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
