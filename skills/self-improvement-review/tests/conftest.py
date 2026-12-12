"""The skill's scripts on the path, imported as modules, and helpers to write the files they read:
transcripts, extracts and notes."""
import json
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL))


def run(script, *args, home=None):
    """Runs a script of the skill as the skill does (python3 -I); returns the finished process."""
    env = {**os.environ, **({"HOME": str(home)} if home else {})}
    return subprocess.run([sys.executable, "-I", str(SKILL / script), *map(str, args)],
                          capture_output=True, text=True, env=env)


def transcript(path, turns, cwd="/nowhere", start="2026-12-10T10:00:00.000Z"):
    """A saved session: turns as [(user text, claude text)]."""
    with open(path, "w", encoding="utf-8") as f:
        for user, claude in turns:
            f.write(json.dumps({"type": "user", "cwd": cwd, "timestamp": start,
                                "message": {"content": user}}) + "\n")
            f.write(json.dumps({"type": "assistant", "timestamp": start,
                                "message": {"content": [{"type": "text", "text": claude}]}}) + "\n")
    return path


def records(ns, frm=None):
    """Extract records numbered ns, user and claude in turn unless frm is given."""
    return [{"n": n, "from": frm or ("user" if n % 2 else "claude"), "type": "text", "text": f"r{n}"}
            for n in ns]


def note(path, session, project, recs, cwd=None):
    """A note of the self-improvement-note skill, with its session and dialogue records."""
    body = "".join(json.dumps(r) + "\n" for r in recs)
    where = f", in {cwd}" if cwd else ""
    path.write_text(f"# A slip\n\n- Session: {session} (project {project}{where})\n\n"
                    f"```jsonl\n{body}```\n", encoding="utf-8")
    return path
