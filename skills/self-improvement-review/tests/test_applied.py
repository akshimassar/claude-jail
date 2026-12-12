"""applied.py: a change adopted when at least half of its lines are as it left them (short lines
counted only without longer ones), re-checked whatever it was found before; unchecked when its
file is missing or it has no lines; ids unique per review; removed lines and since recorded."""
import json
import os

import applied


def entry(i, status, lines, file="CLAUDE.md", removed=()):
    return {"id": i, "title": i, "status": status, "checked": None,
            "rule": [{"file": file, "lines": lines}] if lines else [],
            "removed": [{"file": file, "lines": list(removed)}] if removed else []}


def check(tmp_path, briefs, installed):
    path = tmp_path / "applied.json"
    path.write_text(json.dumps({"briefs": briefs}))
    rules = tmp_path / "rules"
    rules.mkdir(exist_ok=True)
    (rules / "CLAUDE.md").write_text(installed)
    out = applied.check(str(path), str(rules), "2026-12-12")
    return out, {b["id"]: b["status"] for b in json.loads(path.read_text())["briefs"]}


def test_half_of_the_lines_is_enough(tmp_path):
    out, status = check(tmp_path, [entry("half", "candidate", ["one", "two"]),
                                   entry("less", "candidate", ["one", "three", "four"])],
                        "one\n  extra   words\n")
    assert status == {"half": "adopted", "less": "not adopted"}
    assert out["adopted"][0]["found"] == "1/2"


def test_whitespace_aside(tmp_path):
    _, status = check(tmp_path, [entry("a", "candidate", ["a  rule\twith  spaces"])],
                      "a rule with\nspaces\n")
    assert status == {"a": "adopted"}


def test_missing_file_is_unchecked(tmp_path):
    out, status = check(tmp_path, [entry("p", "adopted", ["x"], "projects/-p/w/CLAUDE.md")], "x\n")
    assert out["unchecked"] == [{"id": "p", "title": "p"}]
    assert status == {"p": "adopted"}


def test_every_status_checked_again(tmp_path):
    briefs = [entry("late", "not adopted", ["installed later"]),
              entry("back", "removed", ["put back"]),
              entry("gone", "adopted", ["taken out"]),
              entry("still", "not adopted", ["never"]),
              entry("again", "removed", ["still gone"])]
    _, status = check(tmp_path, briefs, "installed later\nput back\n")
    assert status == {"late": "adopted", "back": "adopted", "gone": "removed",
                      "still": "not adopted", "again": "removed"}


def review(tmp_path, name, ids):
    """A review's work directory with drafts ids, each adding one line, merged in that order."""
    work = tmp_path / name
    for d in ("base", "rules", *(f"drafts/{i}" for i in ids)):
        os.makedirs(work / d)
    (work / "base" / "CLAUDE.md").write_text("old\n")
    (work / "rules" / "CLAUDE.md").write_text("old\n" + "".join(f"rule of {i}\n" for i in ids))
    for i in ids:
        (work / "drafts" / i / "CLAUDE.md").write_text(f"old\nrule of {i}\n")
    (work / "draft.json").write_text(json.dumps({
        "merge": {"order": ids}, "drafted": [{"id": i, "title": i, "refs": []} for i in ids]}))
    return str(work)


def test_ids_unique_per_review(tmp_path):
    path = str(tmp_path / "applied.json")
    first = review(tmp_path, "first", ["B1", "B2"])
    applied.record(path, first, str(tmp_path / "x"), "2026-12-12")
    applied.record(path, review(tmp_path, "second", ["B1"]), str(tmp_path / "x"), "2026-12-12")
    ids = [b["id"] for b in applied.load(path)["briefs"]]
    assert ids == ["2026-12-12:B1", "2026-12-12:B2", "2026-12-12-2:B1"]
    # The first review recorded again replaces its own, under its ids.
    applied.record(path, first, str(tmp_path / "x"), "2026-12-13")
    ids = sorted(b["id"] for b in applied.load(path)["briefs"])
    assert ids == ["2026-12-12-2:B1", "2026-12-12:B1", "2026-12-12:B2"]
    b1 = next(b for b in applied.load(path)["briefs"] if b["id"] == "2026-12-12:B1")
    assert b1["rule"] == [{"file": "CLAUDE.md", "lines": ["rule of B1"]}]
    assert b1["diff"].startswith("--- a/CLAUDE.md")


LONG = "Ask before deleting anything the user made"


def test_short_lines_count_only_alone(tmp_path):
    # The fence and the heading are in the installed rules anyway; the rule line isn't.
    out, status = check(tmp_path, [entry("a", "candidate", ["```", "## Steps", LONG]),
                                   entry("b", "candidate", ["```", "## Steps"])],
                        "## Steps\n```\ncode\n```\n")
    assert status == {"a": "not adopted", "b": "adopted"}
    assert out["not adopted"][0]["found"] == "0/1"


def test_rewrapped_line_found(tmp_path):
    _, status = check(tmp_path, [entry("a", "candidate", [LONG])],
                      "- Ask before deleting anything\n  the user made.\n")
    assert status == {"a": "adopted"}


def test_removed_lines_gone(tmp_path):
    out, status = check(tmp_path, [entry("del", "candidate", [], removed=[LONG]),
                                   entry("kept", "candidate", [], removed=[LONG + " too"]),
                                   entry("none", "candidate", [])],
                        LONG + " too\n")
    assert status == {"del": "not adopted", "kept": "not adopted", "none": "candidate"}
    _, status = check(tmp_path, [entry("del", "candidate", [], removed=[LONG])], "other\n")
    assert status == {"del": "adopted"}
    assert out["unchecked"] == [{"id": "none", "title": "none"}]


def test_record_keeps_removed_lines_and_since(tmp_path):
    work = review(tmp_path, "w", ["B1"])
    os.makedirs(tmp_path / "x")
    (tmp_path / "x" / "manifest.json").write_text(json.dumps({"sessions": [
        {"id": "s1", "start": "2026-12-11T09:00:00Z"}, {"id": "s2", "start": "2026-12-11T17:00:00Z"},
        {"id": "s3", "start": None}]}))
    with open(os.path.join(work, "drafts", "B1", "CLAUDE.md"), "w") as f:
        f.write("rule of B1\n")
    with open(os.path.join(work, "rules", "CLAUDE.md"), "w") as f:
        f.write("rule of B1\n")
    path = str(tmp_path / "applied.json")
    applied.record(path, work, str(tmp_path / "x"), "2026-12-12")
    b = applied.load(path)["briefs"][0]
    assert b["since"] == "2026-12-11T17:00:00Z"
    assert b["removed"] == [{"file": "CLAUDE.md", "lines": ["old"]}]
    assert applied.listed(path) == []
    b["status"] = "adopted"
    with open(path, "w") as f:
        json.dump({"briefs": [b]}, f)
    assert applied.listed(path)[0]["since"] == "2026-12-11T17:00:00Z"
