"""Tests of the installer: python3 -m pytest installer/tests (from the repository)."""
import io
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from installer import claude_dir, core, files, launchers, packages, settings  # noqa: E402

R1 = {"autoMode": {"allow": ["a"], "environment": ["e1"]},
      "permissions": {"allow": ["Bash(ls)", "Bash(cat)"], "deny": ["Read(x)"], "defaultMode": "auto"},
      "model": "opus"}
R2 = {"autoMode": {"allow": ["b"]},
      "permissions": {"allow": ["Bash(cat)", "Bash(git)"], "ask": ["Edit"]}, "theme": "dark"}
S1 = {"theme": "light",
      "permissions": {"allow": ["Bash(ls)", "Bash(extra)"], "deny": ["Read(x)", "Read(y)"],
                      "defaultMode": "default", "additionalDirectories": ["/a"]},
      "autoMode": {"soft_deny": ["s"]}, "env": {"X": "1"}}
# What the earlier jq version (install-settings) wrote for S1 with R1 and R2, answers y and k
S1_Y = ('{"theme":"dark","permissions":{"allow":["Bash(ls)","Bash(cat)","Bash(git)"],'
        '"deny":["Read(x)"],"defaultMode":"auto","additionalDirectories":["/a"],"ask":["Edit"]},'
        '"autoMode":{"soft_deny":["s"],"allow":["b"],"environment":["e1"]},"env":{"X":"1"},"model":"opus"}')
S1_K = ('{"theme":"dark","permissions":{"allow":["Bash(ls)","Bash(extra)","Bash(cat)","Bash(git)"],'
        '"deny":["Read(x)","Read(y)"],"defaultMode":"auto","additionalDirectories":["/a"],"ask":["Edit"]},'
        '"autoMode":{"soft_deny":["s"],"allow":["b"],"environment":["e1"]},"env":{"X":"1"},"model":"opus"}')


@pytest.fixture
def answers(monkeypatch):
    """answers("y", "n"): the replies to the questions, in order"""
    monkeypatch.setattr(core, "show_diff", lambda *a: None)
    return lambda *replies: monkeypatch.setattr(sys, "stdin", io.StringIO("".join(r + "\n" for r in replies)))


@pytest.fixture
def rules(tmp_path):
    paths = []
    for i, r in enumerate((R1, R2)):
        p = tmp_path / f"r{i}.json"
        p.write_text(json.dumps(r))
        paths.append(str(p))
    return paths


def compact(path):
    return json.dumps(json.loads(Path(path).read_text()), separators=(",", ":"))


@pytest.mark.parametrize("reply, expected", [("y", S1_Y), ("k", S1_K)])
def test_settings_as_jq_wrote_them(tmp_path, monkeypatch, answers, rules, reply, expected):
    target = tmp_path / "settings.json"
    target.write_text(json.dumps(S1))
    monkeypatch.setenv("CLAUDE_SETTINGS", str(target))
    answers(reply)
    plan = core.Plan()
    settings.ask_settings(plan, rules)
    assert json.loads(target.read_text()) == S1  # nothing written before apply()
    plan.apply()
    assert compact(target) == expected


def test_settings_skipped_on_n(tmp_path, monkeypatch, answers, rules):
    target = tmp_path / "settings.json"
    target.write_text(json.dumps(S1))
    monkeypatch.setenv("CLAUDE_SETTINGS", str(target))
    answers("n")
    plan = core.Plan()
    settings.ask_settings(plan, rules)
    assert plan.actions == []


def test_settings_rules_checked(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text('{"permissions": {"allow": "Bash"}}')
    with pytest.raises(RuntimeError):
        settings.load_rules(str(bad))


def git(tree, *args):
    subprocess.run(["git", "-C", str(tree), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                   check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    """A tree at its second commit, OLD at its first, and installed copies (DST) of each kind"""
    tree, old, dst = tmp_path / "tree", tmp_path / "old", tmp_path / "dst"
    tree.mkdir()
    git(tree, "init", "-q")
    for name in ("same", "updated", "modeonly", "renamed-old", "local"):
        (tree / name).write_text(f"{name} v1\n")
    git(tree, "add", ".")
    git(tree, "commit", "-qm", "one")
    from_ = subprocess.run(["git", "-C", str(tree), "rev-parse", "HEAD"],
                           capture_output=True, text=True).stdout.strip()
    core.extract(tree, from_, old)
    dst.mkdir()
    for name in ("same", "updated", "modeonly", "local"):
        (dst / name).write_text(f"{name} v1\n")
        os.chmod(dst / name, 0o644)
    (dst / "renamed").write_text("renamed-old v1\n")
    os.chmod(dst / "modeonly", 0o600)
    (dst / "local").write_text("edited here\n")
    (tree / "updated").write_text("updated v2\n")
    (tree / "local").write_text("local v2\n")
    git(tree, "mv", "renamed-old", "renamed")
    (tree / "renamed").write_text("renamed-old v1\nrenamed v2\n")
    (tree / "new").write_text("new v1\n")
    git(tree, "add", "-A")
    git(tree, "commit", "-qm", "two")
    table = [(n, str(dst), 0o644, None) for n in ("same", "updated", "modeonly", "renamed", "local", "new")]
    return tree, old, dst, from_, table


def test_files_sorted(repo):
    tree, old, dst, from_, table = repo
    updated, changed, was = files.sort(table, tree, str(old), from_)
    assert [f.name for f in updated] == ["updated", "modeonly", "renamed", "new"]
    assert [f.name for f in changed] == ["local"]
    assert was == {"renamed": "renamed-old"}


def test_files_installed_after_all_questions(repo, answers):
    tree, old, dst, from_, table = repo
    answers("y", "y")
    plan = core.Plan()
    files.ask_files(plan, table, tree, str(old), from_)
    assert (dst / "local").read_text() == "edited here\n"
    plan.apply()
    for name in ("updated", "modeonly", "renamed", "local", "new"):
        assert (dst / name).read_text() == (tree / name).read_text()
        assert core.file_mode(dst / name) == 0o644
    assert len(list(dst.glob("local.bak.*"))) == 1


def test_decline_stops_with_nothing_planned(repo, answers):
    tree, old, dst, from_, table = repo
    answers("y", "n")
    plan = core.Plan()
    with pytest.raises(core.Declined):
        files.ask_files(plan, table, tree, str(old), from_)
    assert core.run(lambda: files.ask_files(core.Plan(), table, tree, str(old), from_),
                    lambda plan: pytest.fail("nothing is written"), "") == 1


def test_end_of_input_declines(repo, answers):
    tree, old, dst, from_, table = repo
    answers()
    with pytest.raises(core.Declined):
        files.ask_files(core.Plan(), table, tree, str(old), from_)


def test_without_old_tree_all_differing_are_updated(repo):
    tree, old, dst, from_, table = repo
    updated, changed, _ = files.sort(table, tree)
    assert [f.name for f in updated] == ["updated", "modeonly", "renamed", "local", "new"]
    assert changed == []


def test_installed_without_the_source_directories(tmp_path):
    (tmp_path / "tree/sub").mkdir(parents=True)
    (tmp_path / "tree/sub/tool").write_text("x")
    updated, _, _ = files.sort([("sub/tool", str(tmp_path / "bin"), 0o755, None)], tmp_path / "tree")
    assert [f.dst for f in updated] == [str(tmp_path / "bin/tool")]


def test_unrendered_template_skipped(tmp_path):
    updated, changed, _ = files.sort([("x.in", str(tmp_path / "dst"), 0o644, "x")], tmp_path)
    assert updated == changed == []


def test_command_backups_out_of_path(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "BIN_DIR", str(tmp_path))
    assert core.backup_path(tmp_path / "cmd") == f"{tmp_path}/backup/cmd.bak.{core.STAMP}"
    assert core.backup_path(tmp_path / "sub" / "f") == f"{tmp_path}/sub/f.bak.{core.STAMP}"


def test_old_backups_pruned(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "BIN_DIR", str(tmp_path))
    (tmp_path / "backup").mkdir()
    (tmp_path / "backup" / "a.bak.20000101-000000").write_text("")
    (tmp_path / "backup" / f"b.bak.{core.STAMP}").write_text("")
    core.prune_backups()
    assert [p.name for p in (tmp_path / "backup").iterdir()] == [f"b.bak.{core.STAMP}"]


@pytest.fixture
def pacman(tmp_path, monkeypatch):
    """pacman(missing, check_status=None, install_status=0, sudo=True): PATH with only a fake
    pacman and (with SUDO) sudo. pacman -T prints MISSING and exits 127 when there are any
    (CHECK_STATUS overrides); both log their arguments, pacman to tmp_path/pacman.log, sudo to
    the returned file, and sudo exits INSTALL_STATUS."""
    bin_dir, log = tmp_path / "bin", tmp_path / "sudo.log"
    bin_dir.mkdir()
    monkeypatch.setenv("PATH", str(bin_dir))

    def make(missing, check_status=None, install_status=0, sudo=True):
        status = check_status if check_status is not None else (127 if missing else 0)
        (bin_dir / "pacman").write_text(
            f'#!/bin/sh\necho "$@" >> {tmp_path}/pacman.log\n'
            + "".join(f"echo '{m}'\n" for m in missing) + f"exit {status}\n")
        os.chmod(bin_dir / "pacman", 0o755)
        if sudo:
            (bin_dir / "sudo").write_text(f'#!/bin/sh\necho "$@" >> {log}\nexit {install_status}\n')
            os.chmod(bin_dir / "sudo", 0o755)
        return log
    return make


def test_packages_none_missing_no_question(tmp_path, pacman, answers):
    log = pacman([])
    answers()  # a question would read end of input and decline
    assert packages.ensure(["a", "b>=2"]) is True
    assert (tmp_path / "pacman.log").read_text() == "-T a b>=2\n"
    assert not log.exists()


@pytest.mark.parametrize("reply", ["y", ""])
def test_packages_missing_listed_and_installed_on_yes(pacman, answers, capsys, reply):
    log = pacman(["b", "c>=2"])
    answers(reply)
    assert packages.ensure(["a", "b", "c>=2"]) is True
    assert "b c>=2" in capsys.readouterr().out
    assert log.read_text() == "pacman -S --needed b c>=2\n"


@pytest.mark.parametrize("replies", [("n",), ()])
def test_packages_declined_stops(pacman, answers, replies):
    log = pacman(["b"])
    answers(*replies)
    assert packages.ensure(["a", "b"]) is False
    assert not log.exists()


def test_packages_failed_install_stops(pacman, answers):
    pacman(["b"], install_status=1)
    answers("y")
    assert packages.ensure(["a", "b"]) is False


def test_packages_without_sudo_stops(pacman, answers):
    pacman(["b"], sudo=False)
    answers("y")
    assert packages.ensure(["a", "b"]) is False


def test_packages_failed_check_stops(pacman, answers):
    log = pacman([], check_status=1)
    answers()
    assert packages.ensure(["a"]) is False
    assert not log.exists()


def test_packages_without_pacman_warns_and_goes_on(tmp_path, monkeypatch, answers, capsys):
    monkeypatch.setenv("PATH", str(tmp_path))
    answers()
    assert packages.ensure(["a", "b"]) is True
    assert "a b" in capsys.readouterr().err


def test_packages_lists_combined_in_order_once():
    assert packages.combine(["a", "b"], ["c", "a"]) == ["a", "b", "c"]


# A stand-in for the Launcher, and for what could be mistaken for it: with "handler", it says
# when SIGUSR1 came
STAND_IN = """#!/usr/bin/env python3
import signal, sys
def on_restart(*_):
    print("SIGUSR1", flush=True)
    sys.exit()
def on_term(*_):  # a SIGUSR1 that came before is handled first
    sys.exit(3)
signal.signal(signal.SIGTERM, on_term)
if "handler" in sys.argv:
    signal.signal(signal.SIGUSR1, on_restart)
print("ready", flush=True)
while True:
    signal.pause()
"""


@pytest.fixture
def start(tmp_path, monkeypatch):
    """start(command, ...): a stand-in, running and ready. BIN_DIR is a symlink to a directory of
    this test, so that no real Launcher is matched."""
    (tmp_path / "real.bin").mkdir()
    (tmp_path / "bin").symlink_to("real.bin")
    for name in ("claude", "claude-desktop"):
        (tmp_path / "bin" / name).write_text(STAND_IN)
        (tmp_path / "bin" / name).chmod(0o755)
    monkeypatch.setattr(core, "BIN_DIR", str(tmp_path / "bin"))
    started = []

    def start(*command, **kw):
        p = subprocess.Popen([str(c) for c in command], stdout=subprocess.PIPE, text=True, **kw)
        started.append(p)
        assert p.stdout.readline() == "ready\n"
        return p
    yield start
    for p in started:
        p.kill()
        p.communicate()


def test_launchers_restarted(tmp_path, start, capsys):
    ps = [start(tmp_path / "bin/claude", "handler"),
          start(tmp_path / "real.bin/claude", "--no-tmux", "/work dir", "handler")]
    assert sorted(launchers.restartable()) == sorted(p.pid for p in ps)
    launchers.restart_running()
    assert [p.communicate(timeout=10)[0] for p in ps] == ["SIGUSR1\n"] * 2
    out = capsys.readouterr().out
    assert all(f"(pid {p.pid})" in out for p in ps)


def test_other_processes_get_no_signal(tmp_path, start, capsys):
    claude = tmp_path / "bin/claude"
    ps = [start(claude),  # still starting: no handler yet
          start(tmp_path / "bin/claude-desktop", "handler"),
          start("python3", "-c", STAND_IN, claude, "handler"),
          # Original Claude Code, with a handler of its own
          start("claude", "-c", STAND_IN, claude, "handler", executable=sys.executable),
          # The shell that started a Launcher, or an editor
          start("sh", "-c", "trap 'exit 3' TERM; echo ready; read line", claude, stdin=subprocess.PIPE)]
    assert launchers.restartable() == []
    launchers.restart_running()
    for p in ps:
        p.terminate()
        assert (p.communicate(timeout=10)[0], p.returncode) == ("", 3)
    assert "restarting" not in capsys.readouterr().out


def test_launcher_ended_meanwhile(tmp_path, start, monkeypatch, capsys):
    p = start(tmp_path / "bin/claude", "handler")
    p.kill()
    p.wait()
    monkeypatch.setattr(launchers, "restartable", lambda: [p.pid])
    launchers.restart_running()
    assert "restarting" not in capsys.readouterr().out


@pytest.mark.parametrize("pgrep", [None, "#!/bin/sh\necho bad option >&2\nexit 2\n"])
def test_launchers_not_found_is_a_warning(tmp_path, monkeypatch, capsys, pgrep):
    if pgrep:
        (tmp_path / "pgrep").write_text(pgrep)
        (tmp_path / "pgrep").chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    launchers.restart_running()
    assert "not restarted" in capsys.readouterr().err


# claude_dir.py

@pytest.fixture
def hosts(tmp_path):
    """A tree with a shared skill and agent, linked by the host "here", which has its own too"""
    tree = tmp_path / "tree"
    for name in ("skills/shared/SKILL.md", "skills/shared/tool.py", "skills/shared/tests/test_tool.py",
                 "skills/shared/CLAUDE.md",
                 "skills/unlinked/SKILL.md", "skills/SPEC.md", "agents/shared.md",
                 "hosts/here/skills/own/SKILL.md", "hosts/here/agents/own.md"):
        (tree / name).parent.mkdir(parents=True, exist_ok=True)
        (tree / name).write_text(name)
    (tree / "hosts/here/skills/shared").symlink_to("../../../skills/shared")
    (tree / "hosts/here/agents/shared.md").symlink_to("../../../agents/shared.md")
    return tree


def test_host_files(hosts):
    assert claude_dir.host_files(hosts, "hosts/here", "/c") == [
        ("hosts/here/skills/own/SKILL.md", "/c/skills/own", 0o644, "SKILL.md"),
        ("skills/shared/SKILL.md", "/c/skills/shared", 0o644, "SKILL.md"),
        ("skills/shared/tool.py", "/c/skills/shared", 0o644, "tool.py"),
        ("hosts/here/agents/own.md", "/c/agents", 0o644, "own.md"),
        ("agents/shared.md", "/c/agents", 0o644, "shared.md"),
    ]


def test_directory_without_a_skill_stops(hosts):
    (hosts / "hosts/here/skills/empty").mkdir()
    with pytest.raises(RuntimeError, match="hosts/here/skills/empty has no SKILL.md"):
        claude_dir.host_files(hosts, "hosts/here", "/c")


def test_links_within_the_tree_pass(hosts):
    claude_dir.check_links(hosts)


@pytest.mark.parametrize("target", ["../../../../secret", "{tmp}/secret", "../../../skills/missing"])
def test_links_out_of_the_tree_or_to_nothing_stop(hosts, tmp_path, target):
    (tmp_path / "secret").write_text("key")
    (hosts / "hosts/here/skills/bad").symlink_to(target.format(tmp=tmp_path))
    with pytest.raises(RuntimeError, match="hosts/here/skills/bad is a link to"):
        claude_dir.check_links(hosts)


def test_link_out_through_another_link_stops(hosts, tmp_path):
    (tmp_path / "secret").write_text("key")
    (hosts / "skills/shared/out").symlink_to(tmp_path)
    (hosts / "hosts/here/agents/bad.md").symlink_to("../../../skills/shared/out/secret")
    with pytest.raises(RuntimeError, match="is a link to"):
        claude_dir.check_links(hosts)


def test_every_shared_skill_and_agent_of_the_repository_goes_to_some_host():
    root = Path(__file__).resolve().parents[2]
    claude_dir.check_links(root)
    for kind in ("skills", "agents"):
        shared = {p.name for p in (root / kind).iterdir() if p.is_dir() or kind == "agents"}
        assert shared - {p.name for p in root.glob(f"hosts/*/{kind}/*")} == set()
