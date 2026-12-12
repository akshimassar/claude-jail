#!/usr/bin/env python3
"""Move the references of draft.js's briefs to the start of their Claude turn.

Usage: turns.py EXTRACT_DIR ARGS.json

A replay redoes Claude's turn from the reference on, after reading the records before it. A
reference into the middle of a turn (the reply after its edits, say) gives the replay the
turn's earlier tool calls as done, so it can't redo them. Rewrites ARGS.json (draft.js's
args) in place: each brief's refs and goodRefs moved to the "turn" of the record they point at
(extract.py's field: the line where that turn of Claude's starts), duplicates dropped, order
kept. Prints each move to stderr; a reference to a record without a turn (a user record, a
line past the end, a missing extract) is left as it is and reported.
"""

import json
import os
import sys


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    extract_dir, path = sys.argv[1:]
    turns = {}

    def turn_of(ref):
        session, _, line = ref.rpartition(":")
        if session not in turns:
            f = os.path.join(extract_dir, session + ".jsonl")
            turns[session] = {}
            if os.path.isfile(f):
                with open(f, encoding="utf-8") as fh:
                    for raw in fh:
                        r = json.loads(raw)
                        turns[session][r["n"]] = r.get("turn")
        t = turns[session].get(int(line)) if line.isdigit() else None
        if t is None:
            print(f"{ref}: no Claude turn there, left as it is", file=sys.stderr)
            return ref
        moved = f"{session}:{t}"
        if moved != ref:
            print(f"{ref} -> {moved}", file=sys.stderr)
        return moved

    with open(path, encoding="utf-8") as f:
        args = json.load(f)
    for b in args["briefs"]:
        for key in ("refs", "goodRefs"):
            b[key] = list(dict.fromkeys(turn_of(r) for r in b.get(key) or []))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(args, f, indent=1, ensure_ascii=False)
        f.write("\n")


if __name__ == "__main__":
    main()
