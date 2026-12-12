#!/usr/bin/env python3
"""Extract the dialogue of saved Claude Code sessions for the self-improvement-review skill.

Usage: extract.py OUT_DIR --rules RULES_DIR [--then THEN_DIR --repo REPO] [--batch-chars N]
                  [--exclude SESSION_ID]... TRANSCRIPT.jsonl...

Writes OUT_DIR/<session-id>.jsonl per session: one JSON record per line, for each message
the user and Claude exchanged, with skill and tool calls and denied tool calls, without tool
output, other tool errors and thinking: {"n": line number, "from": "user" or "claude",
"type": "text", "skill", "tool", "asks" (a question with options) or "denied", "text"}, and on
Claude's records "turn": the line where its turn starts (its first record after the user's
last text).
Line N is the reference "<session-id>:N". Writes OUT_DIR/manifest.json:
{"sessions": [{"id", "project", "cwd", "file", "lines", "chars", "start", "end", "then"}],
 "batches": [[extract file, ...], ...]}, batches of about N characters (default 200000).

Copies the current rules to RULES_DIR: the global ~/.claude/CLAUDE.md as CLAUDE.md, each
~/.claude/skills/<name>/SKILL.md as skills/<name>/SKILL.md, and per project the CLAUDE.md
files that load for its sessions' working directory as projects/<project>/<absolute path>,
with projects/<project>/ORDER listing them in load order. A project whose working directory
no longer exists gets ORDER with the line "missing".

With --then and --repo (the repository the rules are installed from, e.g. ~/claude-code),
copies the rules in force at each session's start to THEN_DIR/<commit>/, laid out as in
RULES_DIR, from the last commit on the repository's main authored before the session started
(by the author date, which amends and rebases keep, unlike the committer date):
claude-global.md as CLAUDE.md, skills/<name>/SKILL.md and home-skills/<name>/SKILL.md as
skills/<name>/SKILL.md, and the project's CLAUDE.md files as committed then where they lie in
the repository (left out when they didn't exist yet), as they are now elsewhere (no history).
Commits approximate what was installed: install dates are not recorded. The session's "then"
is that directory, or null when the repository has no commit before it (its current rules
apply).
"""

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys

REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
MAX_USER = 4000
# The transcript format is internal to Claude Code and undocumented. A denied tool call is
# taken to be a tool result whose record has a permission decision other than "accept", or
# whose error text is one of Claude Code's denial messages.
DENIAL = re.compile(r"^(The user doesn't want to proceed|Permission to use .* has been denied)")


def text_of(content):
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content if b.get("type") == "text")


def tool_result_text(block):
    c = block.get("content")
    return c if isinstance(c, str) else text_of(c or [])


def denied(rec, block):
    decision = (rec.get("permissionDecision") or {}).get("decision")
    return (decision not in (None, "accept")
            or bool(block.get("is_error") and DENIAL.match(tool_result_text(block).strip())))


def project_rule_files(cwd):
    """The CLAUDE.md files Claude Code loads at launch in cwd besides the global one, in load
    order: from the root down to cwd, and within a directory CLAUDE.md, .claude/CLAUDE.md,
    CLAUDE.local.md (docs: concatenated, the most specific read last)."""
    glob = os.path.realpath(os.path.expanduser("~/.claude/CLAUDE.md"))
    parts = os.path.abspath(cwd).split(os.sep)
    files = []
    for i in range(1, len(parts) + 1):
        d = os.sep + os.path.join(*parts[1:i]) if i > 1 else os.sep
        for name in ("CLAUDE.md", os.path.join(".claude", "CLAUDE.md"), "CLAUDE.local.md"):
            f = os.path.join(d, name)
            if os.path.isfile(f) and os.path.realpath(f) != glob:
                files.append(f)
    return files


def read_file(path):
    with open(path, "rb") as f:
        return f.read()


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def copy_project_rules(pdir, cwd, read):
    """Writes the CLAUDE.md files that load in cwd to pdir/<absolute path>, each as read(path)
    gives it (None: left out), and pdir/ORDER listing them in load order, or "missing" when cwd
    no longer exists."""
    order = []
    if cwd and os.path.isdir(cwd):
        for f in project_rule_files(cwd):
            data = read(f)
            if data is None:
                continue
            rel = f.lstrip(os.sep)
            write(os.path.join(pdir, rel), data)
            order.append(rel)
    else:
        order.append("missing")
    write(os.path.join(pdir, "ORDER"), "".join(o + "\n" for o in order).encode())


def copy_rules(rules_dir, projects):
    home = os.path.expanduser("~/.claude")
    os.makedirs(rules_dir, exist_ok=True)
    shutil.copy(os.path.join(home, "CLAUDE.md"), os.path.join(rules_dir, "CLAUDE.md"))
    skills = os.path.join(home, "skills")
    for name in sorted(os.listdir(skills)) if os.path.isdir(skills) else []:
        src = os.path.join(skills, name, "SKILL.md")
        if os.path.isfile(src):
            os.makedirs(os.path.join(rules_dir, "skills", name), exist_ok=True)
            shutil.copy(src, os.path.join(rules_dir, "skills", name, "SKILL.md"))
    for project, cwd in projects.items():
        copy_project_rules(os.path.join(rules_dir, "projects", project), cwd, read_file)


def git(repo, *args):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True)
    return r.stdout if r.returncode == 0 else None


def commit_before(log, start):
    """The commit of log ([(commit, author time)], all of main) authored last before start (an
    ISO time), or "". By the author date, as amends and rebases rewrite the committer date
    (which git rev-list --before goes by) but keep the author date; and among all commits, as a
    rebase may leave them out of author order."""
    t = datetime.datetime.fromisoformat(start.replace("Z", "+00:00")).timestamp()
    return max(((at, c) for c, at in log if at <= t), default=(0, ""))[1]


def copy_then_rules(then_dir, repo, sessions):
    """Sets each session's "then": the rules as committed on the repository's main before its
    start, written to then_dir/<commit>/ once per commit and project."""
    repo = os.path.realpath(os.path.expanduser(repo))
    out = git(repo, "log", "--format=%H %at", "main") or b""
    log = [(c[:12], int(at)) for c, at in (l.split() for l in out.decode().splitlines())]
    done = set()
    for s in sessions:
        commit = commit_before(log, s["start"]) if s["start"] else ""
        s["then"] = None
        if not commit:
            continue
        cdir = os.path.join(os.path.abspath(then_dir), commit)
        s["then"] = cdir
        if commit not in done:
            done.add(commit)
            write(os.path.join(cdir, "CLAUDE.md"), git(repo, "show", f"{commit}:claude-global.md") or b"")
            names = git(repo, "ls-tree", "-r", "--name-only", commit, "skills", "home-skills") or b""
            for f in names.decode().splitlines():
                parts = f.split("/")
                if len(parts) == 3 and parts[2] == "SKILL.md":
                    write(os.path.join(cdir, "skills", parts[1], "SKILL.md"),
                          git(repo, "show", f"{commit}:{f}"))
        if (commit, s["project"]) in done:
            continue
        done.add((commit, s["project"]))

        # A file in the repository as committed then (left out when it didn't exist yet), any
        # other as it is now.
        def read_then(f, commit=commit):
            real = os.path.realpath(f)
            if real.startswith(repo + os.sep):
                return git(repo, "show", f"{commit}:{os.path.relpath(real, repo)}")
            return read_file(f)

        copy_project_rules(os.path.join(cdir, "projects", s["project"]), s["cwd"], read_then)


def extract(path):
    lines, start, end, cwd = [], None, None, None

    def add(frm, typ, text):
        lines.append({"from": frm, "type": typ, "text": text.strip()})

    with open(path, encoding="utf-8") as f:
        for raw in f:
            try:
                rec = json.loads(raw)
            except ValueError:
                continue
            if rec.get("isSidechain") or rec.get("type") not in ("user", "assistant"):
                continue
            cwd = cwd or rec.get("cwd")
            msg = rec.get("message") or {}
            content = msg.get("content")
            ts = rec.get("timestamp")
            if rec["type"] == "user":
                if rec.get("isMeta"):
                    continue
                if isinstance(content, list):
                    for b in content:
                        if b.get("type") == "tool_result" and denied(rec, b):
                            add("user", "denied", tool_result_text(b)[:500])
                    t = text_of([b for b in content if b.get("type") == "text"])
                else:
                    t = content or ""
                t = REMINDER.sub("", t).strip()
                if t:
                    if len(t) > MAX_USER:
                        t = t[:MAX_USER] + f" [... {len(t) - MAX_USER} more chars]"
                    add("user", "text", t)
            else:
                for b in content or []:
                    if b.get("type") == "text" and b.get("text", "").strip():
                        add("claude", "text", b["text"])
                    elif b.get("type") == "tool_use":
                        inp = b.get("input") or {}
                        if b.get("name") == "Skill":
                            add("claude", "skill", f"{inp.get('skill')} {inp.get('args', '')}")
                        elif b.get("name") == "AskUserQuestion":
                            add("claude", "asks", json.dumps(inp.get("questions"), ensure_ascii=False))
                        else:
                            d = inp.get("description") or inp.get("file_path") or ""
                            add("claude", "tool", f"{b.get('name')}: {d}")
            if ts:
                start = start or ts
                end = ts
    return lines, start, end, cwd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir")
    ap.add_argument("transcripts", nargs="+")
    ap.add_argument("--rules", required=True)
    ap.add_argument("--then")
    ap.add_argument("--repo")
    ap.add_argument("--batch-chars", type=int, default=200000)
    ap.add_argument("--exclude", action="append", default=[])
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    sessions = []
    for path in a.transcripts:
        sid = os.path.splitext(os.path.basename(path))[0]
        if sid in a.exclude:
            continue
        lines, start, end, cwd = extract(path)
        if not any(l["from"] == "user" and l["type"] == "text" for l in lines):
            continue
        out = os.path.join(os.path.abspath(a.out_dir), sid + ".jsonl")
        body, turn = "", None
        for i, l in enumerate(lines, 1):
            if l["from"] == "user" and l["type"] == "text":
                turn = None
            elif l["from"] == "claude":
                turn = turn or i
                l = {**l, "turn": turn}
            body += json.dumps({"n": i, **l}, ensure_ascii=False) + "\n"
        with open(out, "w", encoding="utf-8") as f:
            f.write(body)
        sessions.append({"id": sid, "project": os.path.basename(os.path.dirname(path)),
                         "cwd": cwd, "file": out, "lines": len(lines), "chars": len(body),
                         "start": start, "end": end})
    batches, cur, size = [], [], 0
    for s in sorted(sessions, key=lambda s: (s["project"], s["start"] or "")):
        if cur and size + s["chars"] > a.batch_chars:
            batches.append(cur)
            cur, size = [], 0
        cur.append(s["file"])
        size += s["chars"]
    if cur:
        batches.append(cur)
    projects = {}
    for s in sessions:
        projects.setdefault(s["project"], s["cwd"])
    copy_rules(a.rules, projects)
    if a.then and a.repo:
        copy_then_rules(a.then, a.repo, sessions)
    with open(os.path.join(a.out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"sessions": sessions, "batches": batches}, f, indent=1)
    print(f"{len(sessions)} sessions, {sum(s['chars'] for s in sessions)} chars, {len(batches)} batches",
          file=sys.stderr)


if __name__ == "__main__":
    main()
