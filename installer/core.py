"""What the steps share: the questions, the plan of writes, backups and diffs."""
from __future__ import annotations

import datetime
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HOME = str(Path.home())
BIN_DIR = os.environ.get("CLAUDE_BIN_DIR", HOME + "/local/bin")
FJ_DIR = os.environ.get("CLAUDE_FIREJAIL_DIR", HOME + "/.config/firejail")
# The stamp of this run's backups
STAMP = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
STAMP_RE = re.compile(r"^[0-9]{8}-[0-9]{6}$")


class Declined(Exception):
    """A file question was declined: the install stops."""


# Whether the last line written is blank, so that blank lines do not pile up
_blank = False


def say(text=""):
    """TEXT as a line; an empty one only when the last line is not blank already"""
    global _blank
    if not text and _blank:
        return
    print(text, flush=True)
    _blank = not text


def other_output():
    """Another program wrote to the terminal: its last line is not blank."""
    global _blank
    _blank = False


def header(text):
    """A section header, with a blank line before and after it"""
    say()
    say(f"=== {text}")
    say()


def warn(text):
    print(text, file=sys.stderr, flush=True)


def ask(prompt):
    """The answer to PROMPT, lower case, after a blank line; an empty answer counts as y, end
    of input as n."""
    say()
    sys.stdout.write(prompt + " ")
    sys.stdout.flush()
    other_output()
    line = sys.stdin.readline()
    if not line:
        return "n"
    return line.strip().lower() or "y"


def show_path(path):
    """PATH with ~ for the home directory"""
    path = str(path)
    return "~" + path[len(HOME):] if path.startswith(HOME + "/") else path


# delta's options beyond side by side; a setup may set its own style.
DELTA_ARGS = []


def show_diff(old_label, new_label, old, new):
    """delta side by side, changed lines on a dark background, changed words on a brighter one,
    syntax highlighted (DELTA_ARGS may change that), when delta is installed; a coloured diff -u
    otherwise. OLD and NEW are paths; a missing one counts as empty."""
    old = old if os.path.exists(old) else "/dev/null"
    new = new if os.path.exists(new) else "/dev/null"
    diff = ["diff", "-u", "--label", old_label, "--label", new_label, old, new]
    if shutil.which("delta"):
        p = subprocess.Popen(diff, stdout=subprocess.PIPE)
        subprocess.run(["delta", "--paging=never", "--side-by-side", *DELTA_ARGS], stdin=p.stdout)
        p.stdout.close()
        p.wait()
    else:
        subprocess.run(diff[:1] + ["--color=always"] + diff[1:])
    other_output()


def show_text_diff(old_label, new_label, old_text, new_text):
    with tempfile.TemporaryDirectory() as d:
        a, b = Path(d, "old"), Path(d, "new")
        a.write_text(old_text)
        b.write_text(new_text)
        show_diff(old_label, new_label, str(a), str(b))


def same_content(a, b):
    try:
        with open(a, "rb") as fa, open(b, "rb") as fb:
            return fa.read() == fb.read()
    except OSError:
        return False


def file_mode(path):
    return os.stat(path).st_mode & 0o7777


def mode_change(dst, mode):
    """"mode OLD -> MODE" when DST exists with another mode, else ''"""
    if os.path.exists(dst) and file_mode(dst) != mode:
        return f"mode {file_mode(dst):o} -> {mode:o}"
    return ""


def backup_path(path):
    """Where PATH's backup goes. Commands are backed up into BIN_DIR/backup, not next to them:
    launchers such as gmrun offer every file in a PATH directory as a command, executable or
    not. Other files are backed up next to them."""
    path = str(path)
    if os.path.dirname(path) == BIN_DIR:
        os.makedirs(BIN_DIR + "/backup", exist_ok=True)
        return f"{BIN_DIR}/backup/{os.path.basename(path)}.bak.{STAMP}"
    return f"{path}.bak.{STAMP}"


def install_file(src, dst, mode):
    """Back up DST when its content differs, then put SRC there with MODE, by rename."""
    if os.path.exists(dst) and not same_content(src, dst):
        bak = backup_path(dst)
        shutil.copy2(dst, bak)
        os.chmod(bak, file_mode(bak) & ~0o111)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".install.", dir=os.path.dirname(dst))
    try:
        with os.fdopen(fd, "wb") as out, open(src, "rb") as f:
            shutil.copyfileobj(f, out)
        os.chmod(tmp, mode)
        os.replace(tmp, dst)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def prune_backups():
    """Remove command backups (in BIN_DIR/backup) older than 14 days, by the stamp in their name."""
    cutoff = (datetime.datetime.now() - datetime.timedelta(days=14)).strftime("%Y%m%d-%H%M%S")
    d = Path(BIN_DIR, "backup")
    if not d.is_dir():
        return
    for f in sorted(d.glob("*.bak.*")):
        s = f.name.rsplit(".bak.", 1)[1]
        if f.is_file() and STAMP_RE.match(s) and s < cutoff:
            f.unlink()
            say(f"removed    {f} (older than 14 days)")


class Plan:
    """The writes the questions decided on, done in order by apply()."""

    def __init__(self):
        self.actions = []

    def add(self, action):
        self.actions.append(action)

    def apply(self):
        for action in self.actions:
            action()


def ask_removals(plan, obsolete):
    """Ask once about all (name, directory) in OBSOLETE that exist: files an earlier version
    installed, no longer used. y removes them, each kept as a backup."""
    found = [f"{directory}/{name}" for name, directory in obsolete
             if os.path.lexists(f"{directory}/{name}")]
    if not found:
        return
    say()
    say("No longer installed:")
    for dst in found:
        say(f"  {dst}")
    if ask("Remove them? [Y/n]") != "y":
        for dst in found:
            say(f"kept       {dst}")
        return

    def remove():
        for dst in found:
            bak = backup_path(dst)
            shutil.move(dst, bak)
            os.chmod(bak, file_mode(bak) & ~0o111)
            say(f"removed    {dst} (backup {bak})")
    plan.add(remove)


def git(tree, *args, check=True):
    """git's output in TREE, stripped"""
    r = subprocess.run(["git", "-C", str(tree), *args], capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout.strip()


def installed_commit(tree):
    """The commit installed last (the local branch installed of the repository TREE was cloned
    from), or None"""
    r = subprocess.run(["git", "-C", str(tree), "fetch", "-q", "origin", "refs/heads/installed"],
                       capture_output=True)
    return git(tree, "rev-parse", "FETCH_HEAD") if r.returncode == 0 else None


def extract(tree, commit, directory):
    """TREE's COMMIT unpacked into DIRECTORY"""
    os.makedirs(directory)
    archive = subprocess.Popen(["git", "-C", str(tree), "archive", commit], stdout=subprocess.PIPE)
    subprocess.run(["tar", "-x", "-C", str(directory)], stdin=archive.stdout, check=True)
    archive.stdout.close()
    if archive.wait():
        raise RuntimeError(f"git archive {commit} failed")


def run(ask_phase, apply_phase, stopped):
    """Ask everything (ASK_PHASE returns the Plan), then write it (APPLY_PHASE(plan)).
    STOPPED(what) says what was not done when it stops while writing. Returns the exit status."""
    try:
        plan = ask_phase()
    except Declined as e:
        warn(f"declined   {e}: install stopped, nothing installed")
        return 1
    except KeyboardInterrupt:
        warn("\nInterrupted: nothing installed")
        return 130
    header("Installing")
    try:
        apply_phase(plan)
    except KeyboardInterrupt:
        warn("\nInterrupted while installing: " + stopped)
        return 130
    return 0
