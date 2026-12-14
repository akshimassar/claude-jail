#!/bin/bash
# Set the title of the current Claude Code session: append an ai-title record
# to its transcript (the session picks the last one up while running), after
# clearing any custom title (/rename), which would override it. How Claude Code
# stores titles, as observed: NOTES.md next to this script.
# Usage: set-title.sh <title>
set -euo pipefail

title=$1
session_id=${CLAUDE_CODE_SESSION_ID:?not set: not run from a Claude Code session}
shopt -s nullglob
paths=(~/.claude/projects/*/"$session_id".jsonl)
if (( ${#paths[@]} != 1 )); then
    echo "expected one transcript for $session_id, found ${#paths[@]}" >&2
    exit 1
fi
transcript=${paths[0]}

custom=${transcript%.jsonl}/custom-title.json
if [[ -e $custom ]]; then
    echo "removing $custom: $(cat "$custom")"
    rm "$custom"
fi

# Append, not rewrite: Claude Code keeps appending to the file meanwhile.
# An empty custom-title record clears the one /rename appended.
custom_title=$(jq -r 'select(.type == "custom-title") | .customTitle' "$transcript" | tail -n 1)
if [[ -n $custom_title ]]; then
    echo "clearing the custom title '$custom_title'"
    jq -nc --arg s "$session_id" \
        '{type: "custom-title", customTitle: "", sessionId: $s}' >> "$transcript"
fi
jq -nc --arg t "$title" --arg s "$session_id" \
    '{type: "ai-title", aiTitle: $t, sessionId: $s}' >> "$transcript"
echo "$transcript: title set to '$title'"
