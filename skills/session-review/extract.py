#!/usr/bin/env python3
"""Extract the dialogue of saved Claude Code sessions for the session-review skill.

Usage: extract.py OUT_DIR [--batch-chars N] [--exclude SESSION_ID]... TRANSCRIPT.jsonl...

Writes OUT_DIR/<session-id>.jsonl per session: one JSON record per line, for each message
the user and Claude exchanged, with skill and tool calls and denied tool calls, without tool
output, other tool errors and thinking: {"n": line number, "from": "user" or "claude",
"type": "text", "skill", "tool", "asks" (a question with options) or "denied", "text"}.
Line N is the reference "<session-id>:N". Writes OUT_DIR/manifest.json:
{"sessions": [{"id", "project", "file", "lines", "chars", "start", "end"}],
 "batches": [[extract file, ...], ...]}, batches of about N characters (default 200000).
"""

import argparse
import json
import os
import re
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


def extract(path):
    lines, start, end = [], None, None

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
    return lines, start, end


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir")
    ap.add_argument("transcripts", nargs="+")
    ap.add_argument("--batch-chars", type=int, default=200000)
    ap.add_argument("--exclude", action="append", default=[])
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    sessions = []
    for path in a.transcripts:
        sid = os.path.splitext(os.path.basename(path))[0]
        if sid in a.exclude:
            continue
        lines, start, end = extract(path)
        if not any(l["from"] == "user" and l["type"] == "text" for l in lines):
            continue
        out = os.path.join(os.path.abspath(a.out_dir), sid + ".jsonl")
        body = "".join(json.dumps({"n": i, **l}, ensure_ascii=False) + "\n"
                       for i, l in enumerate(lines, 1))
        with open(out, "w", encoding="utf-8") as f:
            f.write(body)
        sessions.append({"id": sid, "project": os.path.basename(os.path.dirname(path)),
                         "file": out, "lines": len(lines), "chars": len(body),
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
    with open(os.path.join(a.out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"sessions": sessions, "batches": batches}, f, indent=1)
    print(f"{len(sessions)} sessions, {sum(s['chars'] for s in sessions)} chars, {len(batches)} batches",
          file=sys.stderr)


if __name__ == "__main__":
    main()
