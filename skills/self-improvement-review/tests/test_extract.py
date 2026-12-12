"""extract.py: its arguments in any order, with or without notes; the excerpts it keeps from
notes and applied.json (gaps); --excerpt."""
import json

import pytest

import extract
from conftest import note, records, run, transcript


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    (h / ".claude").mkdir(parents=True)
    (h / ".claude" / "CLAUDE.md").write_text("global rules\n")
    return h


@pytest.fixture
def sessions(tmp_path):
    d = tmp_path / "projects" / "-proj"
    d.mkdir(parents=True)
    return [transcript(d / "s1.jsonl", [("hello", "hi")]),
            transcript(d / "s2.jsonl", [("again", "sure"), ("more", "ok")])]


def manifest(out):
    return json.loads((out / "manifest.json").read_text())


@pytest.mark.parametrize("order", ["notes first", "transcripts first", "mixed"])
def test_notes_and_transcripts_in_any_order(tmp_path, home, sessions, order):
    n1 = note(tmp_path / "n1.md", "gone1", "-proj", records([1, 2]))
    n2 = note(tmp_path / "n2.md", "gone2", "-proj", records([5, 6]))
    out, notes = tmp_path / "out", ["--notes", n1, "--notes", n2]
    args = {"notes first": [out, "--rules", tmp_path / "rules", *notes, *sessions],
            "transcripts first": [out, *sessions, "--rules", tmp_path / "rules", *notes],
            "mixed": [out, sessions[0], *notes, "--rules", tmp_path / "rules", sessions[1]]}[order]
    r = run("extract.py", *args, home=home)
    assert r.returncode == 0, r.stderr
    m = manifest(out)
    assert {s["id"] for s in m["sessions"]} == {"s1", "s2", "gone1", "gone2"}
    # Only whole transcripts are batched; excerpts are not.
    assert sorted(f.rsplit("/", 1)[1] for b in m["batches"] for f in b) == ["s1.jsonl", "s2.jsonl"]
    gone2 = next(s for s in m["sessions"] if s["id"] == "gone2")
    assert gone2["stored"] == "note" and gone2["first"] == 5


def test_no_notes(tmp_path, home, sessions):
    r = run("extract.py", tmp_path / "out", "--rules", tmp_path / "rules", *sessions, home=home)
    assert r.returncode == 0, r.stderr
    assert {s["id"] for s in manifest(tmp_path / "out")["sessions"]} == {"s1", "s2"}
    assert (tmp_path / "rules" / "CLAUDE.md").read_text() == "global rules\n"
    # The project's working directory no longer exists.
    assert (tmp_path / "rules" / "projects" / "-proj" / "ORDER").read_text() == "missing\n"


def test_out_dir_and_rules_required(tmp_path):
    assert run("extract.py", tmp_path / "out").returncode == 2


def test_stored_keeps_the_longest_run_across_a_gap(tmp_path, capsys):
    applied = tmp_path / "applied.json"
    applied.write_text(json.dumps({"briefs": [{"cases": {
        "s": {"project": "-p", "cwd": "/w", "records": records([1, 2, 3])}}}]}))
    # The note's records join the case's at 4-5 and leave a gap before 9-10.
    n = note(tmp_path / "n.md", "s", "-p", records([3, 4, 5, 9, 10]))
    got = extract.stored(str(applied), [str(n)])
    assert [r["n"] for r in got["s"]["records"]] == [1, 2, 3, 4, 5]
    assert got["s"]["stored"] == "case" and got["s"]["cwd"] == "/w"
    assert "records 1-5 kept" in capsys.readouterr().err


def test_stored_without_a_gap_and_note_cwd(tmp_path, capsys):
    n = note(tmp_path / "n.md", "s", "-p", records([7, 8]), cwd="/w")
    got = extract.stored(None, [str(n)])
    assert got["s"]["cwd"] == "/w" and [r["n"] for r in got["s"]["records"]] == [7, 8]
    assert capsys.readouterr().err == ""


def test_excerpt_starts_at_a_user_text(tmp_path):
    t = transcript(tmp_path / "s.jsonl", [("one", "a"), ("two", "b"), ("three", "c"), ("flag it", "d")])
    r = run("extract.py", "--excerpt", t, "--find", "flag", "--before", "3")
    assert r.returncode == 0, r.stderr
    got = [json.loads(l) for l in r.stdout.splitlines()]
    # Three records back is Claude's "b"; the excerpt goes back to the user text before it.
    assert [x["n"] for x in got] == [3, 4, 5, 6, 7]
    assert got[0]["from"] == "user" and got[-1]["text"] == "flag it"
    assert got[1]["turn"] == 4


def test_excerpt_phrase_not_found(tmp_path):
    t = transcript(tmp_path / "s.jsonl", [("one", "a")])
    r = run("extract.py", "--excerpt", t, "--find", "missing")
    assert r.returncode != 0 and "no user text holds" in r.stderr


def test_commit_before_goes_by_author_date():
    # A rebase put c2 after c1 in history, though c1 was authored later.
    log = [("c3", 300), ("c2", 100), ("c1", 200)]
    assert extract.commit_before(log, "1970-01-01T00:04:00Z") == "c1"
    assert extract.commit_before(log, "1970-01-01T00:01:50Z") == "c2"
    assert extract.commit_before(log, "1970-01-01T00:05:00.000Z") == "c3"
    assert extract.commit_before(log, "1970-01-01T00:00:50Z") == ""
