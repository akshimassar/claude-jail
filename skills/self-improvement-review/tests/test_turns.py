"""turns.py: refs moved to the start of their Claude turn, duplicates dropped, the others kept."""
import json

from conftest import run


def test_refs_moved_to_their_turn(tmp_path):
    extract = tmp_path / "s.jsonl"
    recs = [{"n": 1, "from": "user", "type": "text"},
            {"n": 2, "from": "claude", "type": "tool", "turn": 2},
            {"n": 3, "from": "claude", "type": "text", "turn": 2},
            {"n": 4, "from": "user", "type": "text"}]
    extract.write_text("".join(json.dumps(r) + "\n" for r in recs))
    args = tmp_path / "args.json"
    args.write_text(json.dumps({"briefs": [{"id": "B1", "refs": ["s:3", "s:2", "s:4", "x:5"],
                                            "goodRefs": ["s:3"]}]}))
    r = run("turns.py", tmp_path, args)
    assert r.returncode == 0, r.stderr
    b = json.loads(args.read_text())["briefs"][0]
    assert b["refs"] == ["s:2", "s:4", "x:5"]
    assert b["goodRefs"] == ["s:2"]
    assert "s:3 -> s:2" in r.stderr and "s:4: no Claude turn there" in r.stderr
