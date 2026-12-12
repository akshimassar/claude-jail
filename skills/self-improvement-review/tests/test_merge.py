"""merge.py: drafts patched onto the current rules, a conflicting hunk rejected; the trim's hunks
owned by the briefs whose drafted lines they change, unowned otherwise; rollback."""
import os

import merge

BASE = "".join(f"rule {i}\n" for i in range(1, 21))


def tree(root, text):
    os.makedirs(root, exist_ok=True)
    with open(os.path.join(root, "CLAUDE.md"), "w", encoding="utf-8") as f:
        f.write(text)


def lines(root):
    with open(os.path.join(root, "CLAUDE.md"), encoding="utf-8") as f:
        return f.read().splitlines()


def setup(tmp_path, drafts):
    base, work = str(tmp_path / "base"), str(tmp_path / "work")
    tree(base, BASE)
    for i, text in drafts.items():
        tree(os.path.join(work, "drafts", i), text)
    return base, work


def test_merge_applies_and_rejects_a_conflict(tmp_path):
    base, work = setup(tmp_path, {
        "B1": BASE.replace("rule 3\n", "rule 3\nnew one\n"),
        "B2": BASE.replace("rule 15\n", "rule 15 sharper\n"),
        "B3": BASE.replace("rule 3\n", "rule 3 changed\n")})
    out = merge.merge(base, work, ["B1", "B2", "B3"])
    assert out["applied"] == ["B1", "B2"]
    assert [c["id"] for c in out["conflicts"]] == ["B3"]
    assert out["conflicts"][0]["files"] == ["CLAUDE.md"]
    assert os.path.getsize(out["conflicts"][0]["rejects"]) > 0
    m = lines(os.path.join(work, "merged"))
    assert "new one" in m and "rule 15 sharper" in m and "rule 3 changed" not in m
    assert out["lines"] == {"base": 20, "merged": 21}


def trimmed(tmp_path):
    """B1 adds a line after rule 3, B2 sharpens rule 15; the trim rewords B1's line, drops
    rule 10 of the current rules and leaves B2's alone."""
    base, work = setup(tmp_path, {
        "B1": BASE.replace("rule 3\n", "rule 3\nnew one\n"),
        "B2": BASE.replace("rule 15\n", "rule 15 sharper\n")})
    merge.merge(base, work, ["B1", "B2"])
    merged = "\n".join(lines(os.path.join(work, "merged"))) + "\n"
    tree(os.path.join(work, "rules"), merged.replace("new one\n", "new, shorter\n")
         .replace("rule 10\n", ""))
    return base, work


def test_trim_hunks_owned_by_drafted_lines(tmp_path):
    base, work = trimmed(tmp_path)
    t = merge.trim_hunks(base, work, ["B1", "B2"])
    assert t["touched"] == ["B1"]
    assert [h["briefs"] for h in t["hunks"]] == [["B1"], []]
    assert len(t["unowned"]) == 1 and t["unowned"][0]["merged"] == [10, 11]
    assert t["lines"] == {"base": 20, "merged": 21, "rules": 20}


def test_rollback_undoes_only_the_briefs_hunks(tmp_path):
    base, work = trimmed(tmp_path)
    out = merge.rollback(base, work, ["B1", "B2"], ["B1"])
    assert [h["briefs"] for h in out["undone"]] == [["B1"]]
    r = lines(os.path.join(work, "rules"))
    assert "new one" in r and "new, shorter" not in r
    assert "rule 10" not in r


def test_merge_again_removes_an_earlier_trim(tmp_path):
    base, work = trimmed(tmp_path)
    merge.merge(base, work, ["B1"])
    assert not os.path.exists(os.path.join(work, "rules"))


def test_identical_change_rejects_the_file(tmp_path):
    """--forward takes a change already made for an applied patch and skips the whole file."""
    base, work = setup(tmp_path, {
        "B1": BASE.replace("rule 3\n", "rule 3 x\n"),
        "B2": BASE.replace("rule 3\n", "rule 3 x\n").replace("rule 15\n", "rule 15 y\n")})
    out = merge.merge(base, work, ["B1", "B2"])
    assert [c["id"] for c in out["conflicts"]] == ["B2"]
    assert "rule 15 y" not in lines(os.path.join(work, "merged"))


def test_untrim_removes_the_rules(tmp_path):
    base, work = trimmed(tmp_path)
    assert merge.untrim(base, work) == {"removed": True, "lines": {"base": 20, "merged": 21}}
    assert not os.path.exists(os.path.join(work, "rules"))
    assert merge.untrim(base, work)["removed"] is False
