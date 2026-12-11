---
name: session-review
description: Review saved Claude Code sessions for places where the dialogue went badly (unclear explanations, repeated questions, missing details, frustration, the user saying what Claude should have done), and propose changes to the global CLAUDE.md and the skills, each tested by replaying the dialogues it came from. Started by the user only.
disable-model-invocation: true
---

# Session review

Find where past dialogues went badly because of the instructions Claude follows (the global
CLAUDE.md and the skills), and produce a changed set of those instructions, each change tested
by replaying the dialogues it came from. The result is written to the working directory; this
skill does not change the installed instructions or their sources.

The work runs in two workflows (Workflow tool, with `scriptPath`), shipped next to this file:
find.js and draft.js. Starting this skill is the user's opt-in to them, and the user's say-so to
read the saved sessions they name in step 1, and only those.

## Arguments

1. The sessions to review: projects (directories under `~/.claude/projects`) and/or a date
   range. If the user gave none, ask.
2. The number of agents running at once: 5 unless the user gave another number.

## Steps

### Step 1: Extracts

1. List the session files in scope (`~/.claude/projects/<project>/*.jsonl`, by modification
   time for a date range). Leave out the current session.
2. Set up the directories, with `<date>` today's date:
   1. The work directory `session-review-<date>` in the working directory.
   2. The extract directory `$TMPDIR/session-review-<date>`.
   3. The current rules in `<work>/base`: `~/.claude/CLAUDE.md` as `base/CLAUDE.md`, each
      `~/.claude/skills/<name>/SKILL.md` as `base/skills/<name>/SKILL.md`.
3. Extract the dialogues: `python3 -I <this skill's dir>/extract.py <extract dir> --exclude
   <current session id> <session files>`. It writes one `<session-id>.jsonl` per session (one
   JSON record per line, a message each; `<session-id>:<line>` is a reference) and `manifest.json` with
   the batches, one Find agent each.
4. Tell the user in one line how many sessions and batches there are, and go on.

### Step 2: Find, group, merge

Run find.js with args `{batches, extractDir, rulesDir: <work>/base, agents}`. It finds the
incidents per batch, groups duplicates and related ones, merges each group into one brief
(problem and fix, a sentence or two each), and drops those not worth a change: rare, cheap for
the user, or not fixable by a rule. Write its result to `<work>/find.json`.

### Step 3: The user's review

Show the briefs in the terminal as a numbered list (B1, B2, ...), each with its title, how many
incidents it merges, the problem and the proposed fix. Below them, the skipped ones in a
shorter list (S1, S2, ...) with the reason, and the batches or groups that failed, if any. The
user replies by number: comments, corrections, context on how the change should be shaped,
briefs to drop, skipped ones to bring back. Ask about a reply only where it is unclear.

### Step 4: Draft, replay, merge

Run draft.js with args `{briefs, baseDir: <work>/base, workDir: <work>, extractDir, agents,
rounds: 3}`, each brief as `{id, title, problem, fix, comment, refs, goodRefs}` with the user's
comment. For each brief it drafts the change in `<work>/drafts/<id>/` and tests it: a fresh
agent replays Claude's reply at each of the brief's references with the drafted rules (one
reply, not the rest of the dialogue), and another judges whether the problem is gone; the good
cases (goodRefs) are replayed too and must not get worse. A draft that fails is reworked, up to
3 rounds, and kept marked as failed after that; a test whose replay or judge failed to run
counts as not run, not as failed. Then all drafts are merged into `<work>/rules`
and trimmed for excessive, overlapping and conflicting rules, and every test is replayed once
more against the merged rules. Write its result to `<work>/draft.json`, and the diff to
`<work>/rules.patch` (`diff -ru base rules`, run in `<work>`).

### Step 5: Report

1. Per brief: what changed, in which file, the replay results (rounds needed, the final replay)
   and, for those that failed, what still goes wrong.
2. What the merge trimmed, merged or left as a conflict.
3. Where the result is: `<work>/rules` and `<work>/rules.patch`, and the diff command.
4. What was not covered: batches or groups that failed, replays that failed to run.

The extracts in TMPDIR are deleted after the report.
