# How Claude Code stores session titles

Observed with Claude Code 2.1.299, December 2026; `set-title.sh` relies on it. For whoever
adapts the script when Claude Code changes this.

- The transcript `~/.claude/projects/<project>/<session id>.jsonl` is JSON Lines; Claude Code
  only appends to it.
- The generated title is an `ai-title` record:
  `{"type":"ai-title","aiTitle":"<title>","sessionId":"<session id>"}`. It is generated once;
  afterwards Claude Code repeatedly re-appends a copy of the session metadata (`last-prompt`,
  `mode`, `permission-mode`, `ai-title`, any `custom-title`), every 20-30 records, mid-turn.
- The copy uses the title from the last record in the transcript, not one kept in memory: an
  `ai-title` appended from outside is read by the running session and copied from then on.
- `/rename` writes `<session id>/custom-title.json` (`{"customTitle":"<title>"}`) and appends a
  `custom-title` record (`{"type":"custom-title","customTitle":"<title>","sessionId":...}`). The
  custom title overrides the `ai-title`, also after a restart, and is copied with the metadata,
  so deleting the file alone doesn't remove it. It also stays in effect in a new dialog
  (`/clear`) until Claude Code restarts, which is why the skill doesn't use it.
- An appended empty `custom-title` record (`"customTitle":""`) clears it: the metadata copies
  stop including a `custom-title`, and `/resume` and the status line show the `ai-title` again.
  The place in the interface that shows a custom title still showed the old one in that
  session.
