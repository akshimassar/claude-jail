#!/usr/bin/env python3
"""Extract the dialogue of saved Claude Code sessions for the session-review skill.

Usage: extract.py OUT_DIR [--batch-chars N] [--exclude SESSION_ID]... TRANSCRIPT.jsonl...

Writes OUT_DIR/<session-id>.txt per session: one numbered line per message the user
and Claude exchanged, with skill calls and denied tool calls, without tool output and
thinking. Line [N] is the reference "<session-id>:N". Writes OUT_DIR/manifest.json:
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


def text_of(content):
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content if b.get("type") == "text")


def tool_result_text(block):
    c = block.get("content")
    return c if isinstance(c, str) else text_of(c or [])


def one_line(s):
    return s.strip().replace("\n", "\n    ")


def extract(path):
    lines, start, end = [], None, None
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
                        if b.get("type") == "tool_result" and b.get("is_error"):
                            t = tool_result_text(b)
                            if "user" in t.lower():
                                lines.append("TOOL DENIED/FAILED: " + one_line(t[:500]))
                    t = text_of([b for b in content if b.get("type") == "text"])
                else:
                    t = content or ""
                t = REMINDER.sub("", t).strip()
                if t:
                    if len(t) > MAX_USER:
                        t = t[:MAX_USER] + f" [... {len(t) - MAX_USER} more chars]"
                    lines.append("USER: " + one_line(t))
            else:
                for b in content or []:
                    if b.get("type") == "text" and b.get("text", "").strip():
                        lines.append("CLAUDE: " + one_line(b["text"]))
                    elif b.get("type") == "tool_use":
                        inp = b.get("input") or {}
                        if b.get("name") == "Skill":
                            lines.append(f"CLAUDE -> skill {inp.get('skill')} {inp.get('args', '')}".rstrip())
                        elif b.get("name") == "AskUserQuestion":
                            lines.append("CLAUDE -> asks: " + one_line(json.dumps(inp.get("questions"), ensure_ascii=False)))
                        else:
                            d = inp.get("description") or inp.get("file_path") or ""
                            lines.append(f"CLAUDE -> tool {b.get('name')}: {d}".rstrip())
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
        if not any(l.startswith("USER: ") for l in lines):
            continue
        out = os.path.join(os.path.abspath(a.out_dir), sid + ".txt")
        body = "".join(f"[{i}] {l}\n" for i, l in enumerate(lines, 1))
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
