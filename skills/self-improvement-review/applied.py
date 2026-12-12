#!/usr/bin/env python3
"""Keep the changes self-improvement reviews proposed, with the dialogues they came from, in
~/.claude/self-review/applied.json, for the reviews after them.

Usage:
  applied.py record APPLIED WORK EXTRACT_DIR [--date DATE]
  applied.py check APPLIED RULES_DIR [--date DATE]
  applied.py list APPLIED
  applied.py removal APPLIED [ID...]

The skill installs nothing, so a change counts as adopted only once a later review finds it
in the installed rules. record keeps each change of a review's result as a candidate; check,
at the next review, marks it adopted or not.

record: appends each brief merged into WORK's result (the merge order in WORK/draft.json) to
APPLIED as {id: "<review>:<brief id>", review: WORK's absolute path, recorded: DATE, since
(the latest start of the sessions in EXTRACT_DIR/manifest.json, the review's last; else the
time of recording), status: "candidate", title, problem, cause, fix, destination, replay (its
draft's status), rule: [{file, lines}] (the lines it added to the result, WORK/rules or else
WORK/merged, against WORK/base, by the file's path under them), removed: [{file, lines}] (the
lines of WORK/base gone from the result that its draft removed too), diff (its draft's diff
against WORK/base), refs, cases: {session id: {project, cwd, first, records}}}: the extract
records its refs need, from the dialogue's first record through the user's first text after
its last ref and a few more (what a replay and its judge read), so they outlive the
transcripts, which Claude Code deletes after 30 days. <review> is DATE, or DATE-2, DATE-3, ...
when another review was recorded under it, so no review replaces another's changes; recording
the same WORK again replaces its own, under the same ids. DATE defaults to today.

check: looks for the lines of each change in RULES_DIR (copies of the installed rules, as
extract.py writes them), whitespace aside, whatever it was found before, so a change installed
later or a rule put back is seen: its rule lines should be there and the lines it removed gone,
counting only lines of 20 characters or more where it has any. A change is "adopted" when at
least half of its lines are as it left them; when fewer, a candidate or one not adopted is "not
adopted", and one adopted or removed is "removed". A change whose files are not in RULES_DIR (a
project out of the review's scope), or with no lines to look for, is left as it is, as
unchecked. Prints {adopted, "not adopted", removed, unchecked}: lists of {id, title}, with
found ("<lines as left>/<lines counted>") but in unchecked.

list: the adopted changes, as find.js's applied arg: [{id, title, problem, rule (its lines as
one text), since (as recorded; the date recorded for changes recorded without it)}].

removal: the adopted changes with rule lines and cases (those named, or all), as draft.js's
removal arg: [{id, title, problem, rule, diff, refs (those with a case)}].
"""

import datetime
import difflib
import json
import os
import sys

# diffs.py lies next to this file; python3 -I leaves the script's directory off the path. No
# __pycache__ is left in the skill's directory.
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
sys.dont_write_bytecode = True
import diffs  # noqa: E402

# Records kept after the user's first text that follows a ref: the judge reads a few more.
AFTER = 3
# A rule line counts in the check only from this many characters (whitespace aside): a heading,
# a code fence or a few generic words are found anywhere.
MIN_CHARS = 20


def load(path):
    if not os.path.isfile(path):
        return {"briefs": []}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def norm(s):
    return " ".join(s.split())


def owned_lines(base, result, drafts, ids):
    """Per brief, the lines of result new against base that its draft added: the same line,
    or else, for a line the merge or the trim reworded, the brief whose added lines it is
    most like (a ratio of 0.6 or more). {id: [{file, lines}]}."""
    out = {i: [] for i in ids}
    for f in diffs.changed_files(base, result):
        b, r = diffs.read_lines(os.path.join(base, f)), diffs.read_lines(os.path.join(result, f))
        added = {}
        for i in ids:
            d = diffs.read_lines(os.path.join(drafts, i, f))
            added[i] = [norm(d[k]) for k in diffs.new_lines(b, d) if norm(d[k])]
        own = {i: [] for i in ids}
        for k in sorted(diffs.new_lines(b, r)):
            line = norm(r[k])
            if not line:
                continue
            exact = [i for i in ids if line in added[i]]
            if exact:
                own[exact[0]].append(r[k].rstrip("\n"))
                continue
            best = max(((difflib.SequenceMatcher(None, line, a).ratio(), i)
                        for i in ids for a in added[i]), default=(0, None))
            if best[0] >= 0.6:
                own[best[1]].append(r[k].rstrip("\n"))
        for i in ids:
            if own[i]:
                out[i].append({"file": f, "lines": own[i]})
    return out


def owned_removed(base, result, drafts, ids):
    """Per brief, the lines of base gone from result that its draft removed too (the same
    line, whitespace aside). {id: [{file, lines}]}."""
    out = {i: [] for i in ids}
    for f in diffs.changed_files(base, result):
        b, r = diffs.read_lines(os.path.join(base, f)), diffs.read_lines(os.path.join(result, f))
        gone = {norm(b[k]) for k in diffs.old_lines(b, r)}
        for i in ids:
            d = diffs.read_lines(os.path.join(drafts, i, f))
            own = [b[k].rstrip("\n") for k in sorted(diffs.old_lines(b, d))
                   if norm(b[k]) and norm(b[k]) in gone]
            if own:
                out[i].append({"file": f, "lines": own})
    return out


def read_extract(extract_dir, session):
    path = os.path.join(extract_dir, session + ".jsonl")
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def cases_of(refs, extract_dir, manifest):
    """The records each session's refs need: from the extract's first record through the
    user's first text after the last ref, and AFTER more."""
    sessions = {s["id"]: s for s in manifest.get("sessions", [])}
    out = {}
    by_session = {}
    for ref in refs:
        session, _, line = ref.rpartition(":")
        if line.isdigit():
            by_session.setdefault(session, []).append(int(line))
    for session, lines in by_session.items():
        records = read_extract(extract_dir, session)
        if not records:
            continue
        last, end = max(lines), None
        for k, r in enumerate(records):
            if r["n"] > last and r["from"] == "user" and r["type"] == "text":
                end = k + AFTER
                break
        kept = records[:end + 1] if end is not None else records
        s = sessions.get(session, {})
        out[session] = {"project": s.get("project"), "cwd": s.get("cwd"),
                        "first": kept[0]["n"], "records": kept}
    return out


def review_tag(briefs, review, date):
    """The first part of the ids of the review in the work directory review: the one it was
    recorded under before, or else date, with -2, -3, ... when another review took it (two
    reviews on one day)."""
    mine = [b["id"].rpartition(":")[0] for b in briefs if b.get("review") == review]
    if mine:
        return mine[0]
    taken = {b["id"].rpartition(":")[0] for b in briefs}
    tag, n = date, 2
    while tag in taken:
        tag, n = f"{date}-{n}", n + 1
    return tag


def record(applied_path, work, extract_dir, date):
    with open(os.path.join(work, "draft.json"), encoding="utf-8") as f:
        result = json.load(f)
    order = (result.get("merge") or {}).get("order") or []
    drafted = {d["id"]: d for d in result.get("drafted", []) if d}
    ids = [i for i in order if i in drafted]
    manifest_path = os.path.join(extract_dir, "manifest.json")
    manifest = {}
    if os.path.isfile(manifest_path):
        with open(manifest_path, encoding="utf-8") as f:
            manifest = json.load(f)
    base = os.path.join(work, "base")
    out_dir = os.path.join(work, "rules")
    if not os.path.isdir(out_dir):
        out_dir = os.path.join(work, "merged")
    drafts = os.path.join(work, "drafts")
    owned = owned_lines(base, out_dir, drafts, ids)
    removed = owned_removed(base, out_dir, drafts, ids)
    # The change is in force for the sessions after the last one the review covered.
    starts = [s["start"] for s in manifest.get("sessions", []) if s.get("start")]
    since = max(starts) if starts else datetime.datetime.now(datetime.timezone.utc).isoformat()
    data = load(applied_path)
    review = os.path.abspath(work)
    tag = review_tag(data["briefs"], review, date)
    data["briefs"] = [b for b in data["briefs"] if b.get("review") != review]
    recorded = []
    for i in ids:
        d = drafted[i]
        entry = {"id": f"{tag}:{i}", "review": review, "recorded": date, "since": since,
                 "status": "candidate", "checked": None,
                 "title": d.get("title"), "problem": d.get("problem"), "cause": d.get("cause"),
                 "fix": d.get("fix"), "destination": d.get("destination"),
                 "replay": d.get("status"), "rule": owned[i], "removed": removed[i],
                 "diff": diffs.draft_diff(base, os.path.join(drafts, i)),
                 "refs": d.get("refs") or [],
                 "cases": cases_of(d.get("refs") or [], extract_dir, manifest)}
        data["briefs"].append(entry)
        recorded.append({"id": entry["id"], "title": entry["title"],
                         "lines": sum(len(r["lines"]) for r in entry["rule"]),
                         "removed": sum(len(r["lines"]) for r in entry["removed"]),
                         "cases": len(entry["cases"])})
    save(applied_path, data)
    return {"recorded": recorded}


def found(rules_dir, rule, removed=()):
    """How many of the change's lines are as it left them in their files under rules_dir: the
    rule's lines there, the lines it removed not there; and how many there are. Each line is
    looked for in its file's text with all whitespace runs as one space, so a rewrapped line
    is found too; only lines of MIN_CHARS or more count, unless none of its lines is that long. None when
    one of its files is not there."""
    lines = []
    for r, kept in [(r, True) for r in rule] + [(r, False) for r in removed]:
        path = os.path.join(rules_dir, r["file"])
        if not os.path.isfile(path):
            return None
        with open(path, encoding="utf-8") as f:
            text = norm(f.read())
        lines += [(len(norm(l)), (norm(l) in text) == kept) for l in r["lines"] if norm(l)]
    counted = [ok for n, ok in lines if n >= MIN_CHARS] or [ok for _, ok in lines]
    return sum(counted), len(counted)


def check(applied_path, rules_dir, date):
    data = load(applied_path)
    out = {"adopted": [], "not adopted": [], "removed": [], "unchecked": []}
    for b in data["briefs"]:
        f = found(rules_dir, b["rule"], b.get("removed") or []) \
            if b["rule"] or b.get("removed") else None
        if f is None:
            out["unchecked"].append({"id": b["id"], "title": b["title"]})
            continue
        there = f[1] > 0 and f[0] * 2 >= f[1]
        # Once adopted, a change whose lines are gone is removed; else it is not adopted (yet).
        status = "adopted" if there else (
            "not adopted" if b["status"] in ("candidate", "not adopted") else "removed")
        b["status"], b["checked"] = status, date
        out[status].append({"id": b["id"], "title": b["title"], "found": f"{f[0]}/{f[1]}"})
    save(applied_path, data)
    return out


def listed(applied_path):
    return [{"id": b["id"], "title": b["title"], "problem": b["problem"],
             "rule": "\n".join(l for r in b["rule"] for l in r["lines"]),
             "since": b.get("since") or b["recorded"]}
            for b in load(applied_path)["briefs"] if b["status"] == "adopted"]


def removal(applied_path, ids):
    return [{"id": b["id"], "title": b["title"], "problem": b["problem"], "rule": b["rule"],
             "diff": b["diff"], "refs": [r for r in b["refs"] if r.rpartition(":")[0] in b["cases"]]}
            for b in load(applied_path)["briefs"]
            if b["status"] == "adopted" and b["rule"] and b.get("cases") and (not ids or b["id"] in ids)]


def main():
    a = sys.argv[1:]
    date = datetime.date.today().isoformat()
    if "--date" in a:
        k = a.index("--date")
        date = a[k + 1]
        a = a[:k] + a[k + 2:]
    if not a or a[0] not in ("record", "check", "list", "removal"):
        sys.exit(__doc__)
    cmd, rest = a[0], a[1:]
    if cmd == "record" and len(rest) == 3:
        out = record(*rest, date)
    elif cmd == "check" and len(rest) == 2:
        out = check(*rest, date)
    elif cmd == "list" and len(rest) == 1:
        out = listed(rest[0])
    elif cmd == "removal" and len(rest) >= 1:
        out = removal(rest[0], rest[1:])
    else:
        sys.exit(__doc__)
    json.dump(out, sys.stdout, indent=1, ensure_ascii=False)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
