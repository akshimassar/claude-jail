---
name: self-improvement-review
description: Review saved Claude Code sessions for places where the dialogue went badly (unclear explanations, repeated questions, missing details, frustration, the user saying what Claude should have done), and propose changes to the global CLAUDE.md, the projects' CLAUDE.md files and the skills, each tested by replaying the dialogues it came from. Started by the user only.
disable-model-invocation: true
---

# Self-improvement review

Find where past dialogues went badly because of the instructions Claude follows (the global
CLAUDE.md, the CLAUDE.md files of the session's project and the skills), and produce a changed set of those instructions, each change tested
by replaying the dialogues it came from. The result is written to the working directory; this
skill does not change the installed instructions or their sources.

The work runs in two workflows (Workflow tool, with `scriptPath`), shipped next to this file:
find.js and draft.js. The Workflow tool takes a `scriptPath` only under the working directory,
so step 1 copies them into the work directory and they run from there. Starting this skill is
the user's opt-in to them, and the user's say-so to read the saved sessions they name in step
1, and only those, the CLAUDE.md files of their projects, and the notes of those projects.

## Arguments

1. The sessions to review: projects (directories under `~/.claude/projects`) and/or a date
   range. If the user gave none, ask.
2. The number of agents running at once: 5 unless the user gave another number.

## Steps

### Step 1: Extracts

1. List the session files in scope (`~/.claude/projects/<project>/*.jsonl`, by modification
   time for a date range). Leave out the current session.
2. Set up the directories, with `<date>` today's date:
   1. The work directory `self-improvement-review-<date>` in the working directory, with copies of
      find.js and draft.js from this skill's directory.
   2. The extract directory `$TMPDIR/self-improvement-review-<date>`.
3. Extract the dialogues and copy the current rules: `python3 -I <this skill's
   dir>/extract.py <extract dir> --rules <work>/base --exclude <current session id> <session
   files>`. It writes one `<session-id>.jsonl` per session (one JSON record per line, a
   message each; `<session-id>:<line>` is a reference) and `manifest.json` with each session's
   project and the batches, one Find agent each. Into `<work>/base` it copies the global
   CLAUDE.md, the skills, and per project the CLAUDE.md files that load in its working
   directory (`projects/<project>/`, in load order in its `ORDER` file).
4. List the notes in scope: `~/.claude/self-review/<project>/*.md` of the projects in scope
   (by the date their name starts with, for a date range), left by the self-improvement-note
   skill when the user gave feedback; not those under `reviewed/`. Read each and sum up its
   problem in one sentence.
5. Tell the user in one line how many sessions, batches and notes there are, and the projects whose
   directory no longer exists (`ORDER` says "missing"; their sessions are reviewed against
   the global rules only), and go on.

### Step 2: Find, group, merge

Run `<work>/find.js` with args `{batches, extractDir, rulesDir: <work>/base, notes, agents}`,
`notes` as `[{path, problem}]`. It finds the incidents per batch, groups duplicates and related
ones, merges each group into one brief (problem and fix, a sentence or two each), and keeps
only those worth a change: recurring (two or more sessions or incidents) or clearly costly, and
fixable by a rule. The briefs come sorted by how many incidents they merge. Write its result to
`<work>/find.json`.

### Step 3: The user's review

Show the briefs in the terminal as a numbered list (B1, B2, ...), each with its title, how many
incidents it merges, the problem and the proposed fix. Below them, the skipped ones in a
shorter list (S1, S2, ...) with the reason, and the batches or groups that failed, if any. The
user replies by number: comments, corrections, context on how the change should be shaped,
briefs to drop, skipped ones to bring back, which briefs are important to them, and which
changes they want made whatever the replays show (a rule they ask for, such as a permission).
Ask about a reply only where it is unclear. Where a reply changes what the problem is or how it
should be fixed, rewrite the brief's problem and fix to match it, so that the tests (the "fixed
since" check too) test what the user means.

### Step 4: Draft, replay, merge

Run `<work>/draft.js` with args `{briefs, baseDir: <work>/base, workDir: <work>, extractDir,
projects, model, agents, rounds: 3}`: each brief as `{id, title, problem, fix, comment,
important, wanted, refs, goodRefs}`, each ref moved to the start of its Claude turn (the `turn`
of the record it points at, so a replay redoes the whole turn, tool calls included), with the
user's comment (it takes precedence over the proposed fix) and `important` true for the briefs
the user marked as important and `wanted` true for the changes they want made whatever the
replays show, `projects` as `{session id: project}` from the manifest, and `model` the alias of
the model this session runs on (e.g. opus). Replays run as Explore agents, which are not given
the installed CLAUDE.md files, so only the rules under test are in force; the model keeps them
on this session's model rather than the Explore default.

For each brief it first replays the brief's references with the current rules: when all pass, a
rule changed since has fixed it, and it is marked "fixed since" (not for a wanted change, which
skips this check). A judge marks a test untestable when the replayed turn never reaches its
situation, as when it depends on tool output a replay does not see; a brief whose tests are all
untestable is drafted all the same, with its good cases tested, and marked "untested".
Otherwise it drafts the change in `<work>/drafts/<id>/` and tests it: a fresh agent replays
Claude's turn at each of the brief's references with the drafted rules (one turn: its tool
calls, written out, and its reply; not the rest of the dialogue), and another judges whether
the problem is gone, as the user's comment shapes it; the good cases (goodRefs) are replayed
too and must not get worse. A flaw the original turn had too, or one the changed rules did not
cause, does not fail a test. A draft is good enough when no good case gets worse and it fixes
the problem in at least one of its tests: "passed" when it fixes it in all of them, "partly
passed" otherwise. A draft that is not is reworked, only in what its problem is about, up to 3
rounds, and kept marked as failed after that; a test whose replay or judge failed to run counts
as not run, not as failed. An important brief gets one more round, and a review of the drafted
rule (wording, fit with the rules around it, the user's comment) that may rework it, once its
draft is good enough or after its last round; a reworked draft is tested again. Then all drafts
are merged into `<work>/rules` and trimmed for excessive, overlapping and conflicting rules,
keeping the important changes' effect first, and every test is replayed once more against the
merged rules. Write its result to `<work>/draft.json`, and the diff to `<work>/rules.patch`
(`diff -ru base rules`, run in `<work>`).

### Step 5: Report

1. Per brief: what changed, in which file, the replay results (rounds needed, the final replay)
   and, for those that failed, what still goes wrong; the briefs marked "fixed since", "partly
   passed" or "untested".
2. What the merge trimmed, merged or left as a conflict.
3. Where the result is: `<work>/rules` and `<work>/rules.patch`, and the diff command.
4. What was not covered: batches or groups that failed, replays that failed to run.
5. The notes it used, which are then moved into `reviewed/` next to them, so the next review
   doesn't take them again.
6. The cost: per workflow, the agents and subagent tokens its completion notice reports, and
   the total, so the skill's scope and settings can be adjusted to it.

The extracts in TMPDIR are deleted after the report.
