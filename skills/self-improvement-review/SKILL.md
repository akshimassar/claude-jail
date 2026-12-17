---
name: self-improvement-review
description: Review saved Claude Code sessions for places where the dialogue went badly (unclear explanations, repeated questions, missing details, frustration, the user saying what Claude should have done), and propose changes to the global CLAUDE.md, the projects' CLAUDE.md files and the skills (or the settings, for a hook or permission rule), each tested by replaying the dialogues it came from; or, in removal mode, test whether the rules earlier reviews added are still needed. Started by the user only.
disable-model-invocation: true
---

# Self-improvement review

**Outdated, needs an update before the next run:** the global instructions are now
`CLAUDE.global.md` (installed as `~/.claude/CLAUDE.md`) plus the `~/.claude/CLAUDE.host.md`
it imports, but `extract.py` still rebuilds them from `claude-global.md` alone. Tell the
user before going on.

Find where past dialogues went badly because of the instructions Claude follows (the global
CLAUDE.md, the CLAUDE.md files of the session's project and the skills), and produce a changed set of those instructions, each change tested
by replaying the dialogues it came from. The result is written to the working directory; this
skill does not change the installed instructions or their sources.

The work is done by two workflows (Workflow tool, with `scriptPath`), stored next to this file:
find.js and draft.js (with merge.py and its diffs.py, which draft.js has an agent run). What
each review proposed is kept, with the dialogues it came from, in
`~/.claude/self-review/applied.json` (applied.py), so later reviews can see which changes were
adopted, whether their problems recur, and test the rules again after the transcripts are
deleted. The Workflow tool accepts a `scriptPath` only under the working directory, so step 1
copies them into the work directory and they run from there. Starting this skill is the user's
permission to run them, and to read the saved sessions they name in step 1, and only those, the
CLAUDE.md files of their projects, the notes of those projects, and applied.json.

The scripts decide on their own, and their comments say how: sample counts, thresholds,
statuses, patching and trimming. This file says what to run and what to show the user.

## Arguments

1. The sessions to review: projects (directories under `~/.claude/projects`) and/or a date
   range. If the user gave none, ask. Or `removal`: the removal mode (below), which reviews no
   sessions.
2. The number of agents running at once: 5 unless the user gave another number.

## Steps

### Step 1: Extracts

1. List the session files in scope (`~/.claude/projects/<project>/*.jsonl`, by modification
   time for a date range). Leave out the current session.
2. Set up the directories, with `<date>` today's date:
   1. The work directory `self-improvement-review-<date>` in the working directory, with copies of
      find.js, draft.js, merge.py and diffs.py from this skill's directory.
   2. The extract directory `$TMPDIR/self-improvement-review-<date>`.
3. List the notes in scope: `~/.claude/self-review/<project>/*.md` of the projects in scope
   (by the date their name starts with, for a date range), left by the self-improvement-note
   skill when the user gave feedback; not those under `reviewed/`. Read each and sum up its
   problem in one sentence.
4. Extract the dialogues and copy the current rules and those of each session's date: `python3
   -I <this skill's dir>/extract.py <extract dir> --rules <work>/base --then <work>/then --repo
   <source repository> --exclude <current session id> --notes <note 1> --notes <note 2> ...
   <session files>`, with one `--notes` per note (none when there are no notes) and the
   repository the rules are installed from (`~/claude-code`; leave out `--then` and `--repo`
   where there is none). It writes one `<session-id>.jsonl` per session (a message per line;
   `<session-id>:<line>` is a reference), `manifest.json` with each session's `project`,
   `start`, `then` and the `batches`, and the rules in `<work>/base` (per project under
   `projects/<project>/`, with an `ORDER` file). A note whose session has no transcript is
   extracted from the dialogue records the note contains: its entry has `stored` and `first`,
   and it is in no batch.
5. See which changes of earlier reviews were adopted: `python3 -I <this skill's dir>/applied.py
   check ~/.claude/self-review/applied.json <work>/base` (a change counts as adopted while most
   of its lines are still in the installed rules; one installed later counts too), then
   `applied.py list ~/.claude/self-review/applied.json` for the adopted ones, for Find.
6. Pick the sessions read openly, once more without a category list, to catch what the
   categories don't describe: 2 (1 when there are fewer than 10 sessions) at random from the
   manifest's sessions with at least 20 lines and no `stored` (`python3 -I` with
   `random.sample`), as their extract files.
7. Tell the user in one line how many sessions, batches and notes there are, the changes of
   earlier reviews found adopted, not adopted, removed or unchecked (by title), and the
   projects whose directory no longer exists (`ORDER` says "missing"; their sessions are
   reviewed against the global rules only), and go on.

### Step 2: Find, group, merge

Run `<work>/find.js` with args `{batches, extractDir, rulesDir: <work>/base, notes, open,
applied, starts, agents}`, `notes` as `[{path, problem}]`, `open` the sessions read openly,
`applied` the output of `applied.py list` and `starts` as `{session id: start}` from the
manifest. It finds the incidents, groups them by cause, counts the recurrences of adopted
changes, and merges each group into a brief (problem, fix, destination, whether a replay can
test it), keeping only those worth a change. Write its result to `<work>/find.json`.

### Step 3: The user's review

Start with the recurrences: per adopted change of an earlier review whose problem occurred
again, in one line, its title and how many occurrences since the date it was recorded, in how
many sessions (e.g. "Edits beyond asked part: 2 recurrences since 2026-12-11, in 2 sessions"); the
briefs that merge them say how they change that rule. Then the occurrences per cause, most
first, in one line each with its count. Then show the briefs as a numbered list (B1, B2, ...),
each with its title, its cause, how many occurrences it merges, the problem, the proposed fix,
its destination, and "not testable by replay" where a replay can't test it (a fixed turn has to
act on tool output, which replays don't include; such a draft is tested on its good cases only).
Below them, the skipped ones in a shorter list (S1, S2, ...) with the reason, and the batches,
open readings or groups that failed, if any. The user replies by number: comments, corrections,
context on how the change should be shaped, another destination, briefs to discard, skipped ones
to include after all, which briefs are important to them, and which changes they want made
whatever the replays show (a rule they ask for, such as a permission).
Ask about a reply only where it is unclear. Where a reply changes what the problem is or how it
should be fixed, rewrite the brief's problem and fix to match it, so that the tests test what
the user means.

### Step 4: Draft, replay, merge

Write the args of `<work>/draft.js` to `<work>/draft-args.json`: `{briefs, baseDir: <work>/base,
workDir: <work>, extractDir, projects, first, then, settingsDir, model, agents, rounds: 3}`,
each brief as `{id, title, problem, fix, cause, destination, testableByReplay, comment,
important, wanted, refs, goodRefs}`, with the user's comment (it takes precedence over the
proposed fix), `important` and `wanted` true for the briefs the user marked so, `projects` as
`{session id: project}`, `first` as `{session id: first}` for the excerpts (`first` above 1)
and `then` as `{session id: then}` from the manifest, `settingsDir` the directory with the
sources of Claude Code's settings (the source repository; `~/.claude` where there is none), and
`model` the alias of the model this session runs on (e.g. opus). Then move each ref and good
ref to the start of its Claude turn, so a replay redoes the whole turn: `python3 -I <this
skill's dir>/turns.py <extract dir> <work>/draft-args.json` (it rewrites the file). Run draft.js
with these args.

Per brief, it replays the tests with the current rules, drafts the change in
`<work>/drafts/<id>/`, and replays the tests with the draft, reworking it for up to `rounds`
rounds (one more, and a review, for an important brief). For a hook or setting brief, it writes
a proposal in `<work>/drafts/<id>/settings/` instead, untested. The good-enough and wanted
drafts are merged into `<work>/merged`, their tests replayed against it, and the merged rules
trimmed into `<work>/rules`, against a budget of 200 lines for the global CLAUDE.md; trim hunks
that make a test regress are undone. Write its result to `<work>/draft.json`, and the diffs,
run in `<work>`: `diff -ru base rules > rules.patch` (the whole change) and `diff -ru merged
rules > trim.patch` (the trim). Where the trim failed, draft.js removes `<work>/rules` and the
result is `<work>/merged`, diffed against base the same way; where the result has `rulesLeft`,
remove `<work>/rules` by hand first.

A brief's status:
1. passed, partly passed: the draft fixes all, or some, of the problem tests and makes no good
   case fail.
2. untested: no test could be decided (not testable by replay, or a settings proposal).
3. not passed: still failing after the last round.
4. not fixable by text: two rounds fixed nothing while the problem still occurred; the
   destination or the test is likely wrong.
5. fixed since: the current rules don't reproduce it, the rules of the session's date do.
6. not reproducible by replay: neither reproduces it; the replay may not recreate the situation.

To merge again without drafting (another choice of drafts, a merge or trim that failed), run
draft.js with `drafted` (the `drafted` of `<work>/draft.json`, without their `samples`, e.g.
with `python3 -I` and `json`) in place of `briefs`, and `merge`, the ids of the drafts to
merge, where they are not the good-enough and the wanted ones.

### Step 5: Report

1. Per brief: its status, what changed, in which file, the replay counts (e.g. "current rules
   0/3, draft 2/2"), the rounds needed, whether it was merged, the final replay with the tests
   that recovered or regressed against the last round, and, for those not passed, what still
   fails. For "fixed since", the counts of the session's date and the current rules; for a
   settings proposal, its diff against `settingsDir` and how to test it by hand. The briefs "not
   reproducible by replay" are shown to the user with their counts, for the user to decide
   whether to change a rule all the same (a wanted change in a later run) or discard them.
2. A spot check of the judge: 3 to 5 samples picked at random from `draft.json` (e.g. with
   `python3 -I` and `random.sample`), from all sets of rules, each with its reference, the
   replayed turn, the judge's checks and its reason. The user confirms or overturns each; an
   overturned one is written as a note (the self-improvement-note skill's format, the rule
   being the judge prompt in draft.js) in `~/.claude/self-review/<this session's project>/`,
   for the next review.
3. The merge: which drafts it merged, the hunks that conflicted and how the agent resolved
   them; then the trim as its own diff (`trim.patch`), what it trimmed, merged or left as a
   conflict, the tests it made regress and the hunks undone for them, the hunks in no draft's
   lines (`unowned`) one by one, each with its text before and after, for the user to keep or
   undo (by hand); and the global CLAUDE.md's line count before, merged and trimmed (`lines` in
   the result) against the budget of 200 lines.
4. Where the result is: `<work>/rules`, `<work>/rules.patch` and `<work>/trim.patch`, and the
   diff commands.
5. What was not covered: batches or groups that failed, replays that failed to run.
6. The notes it used, which are then moved into `reviewed/` next to them, so the next review
   doesn't use them again.
7. The cost: per workflow, the agents and subagent tokens its completion notice reports, and
   the total, so the skill's scope and settings can be adjusted to it.

Then record the merged changes for later reviews: `python3 -I <this skill's dir>/applied.py
record ~/.claude/self-review/applied.json <work> <extract dir>`. Each is recorded as a
candidate, with its rule, its draft's diff and a copy of the dialogue records its tests need, so
its cases remain available after the transcripts are deleted. Say in one line how many were
recorded. The extracts in TMPDIR are deleted after that.

## Removal mode

Run after a model upgrade, together with `/doctor prompt-audit`: whether the rules earlier
reviews added are still needed, as every line uses a little of Claude's attention and a newer
model may no longer need a rule. Each adopted change with stored cases is removed from a
copy of the current rules on its own, and its cases are replayed with and without it. It
changes nothing; the user decides.

1. Set up the work directory `self-improvement-review-removal-<date>` in the working directory
   with a copy of draft.js, and the extract directory
   `$TMPDIR/self-improvement-review-removal-<date>`.
2. Write the stored cases as extracts and copy the current rules: `python3 -I <this skill's
   dir>/extract.py <extract dir> --rules <work>/base --cases
   ~/.claude/self-review/applied.json`. Then `applied.py check
   ~/.claude/self-review/applied.json <work>/base`, and `applied.py removal
   ~/.claude/self-review/applied.json` for the adopted changes with cases.
3. Read each one's rule and leave out those that state what Claude can't know otherwise: facts
   about the user's environment or systems, the user's preferences. Removing them changes
   behaviour the cases may not show. Show the user the list, each with its title, the rule in a
   line, and whether it is tested or left out and why; go on after their reply, with the
   changes they made to the list.
4. Run draft.js with args `{removal: [the changes to test], baseDir: <work>/base, workDir:
   <work>, extractDir, projects, first, model, agents, k: 3}`, `projects` and `first` from the
   manifest as in the review's Step 4. For each change, it writes a copy of the rules without it
   to `<work>/removal/<n>/` and gives the change a status: needed, not working (its problem
   occurs with the rule too), a removal candidate (in no case does the problem occur without
   it), or unclear. Write the result to `<work>/removal.json`.
5. Report per change: its status, the counts per case (e.g. "with 0/3, without 0/3"), and for a
   removal candidate what the copy removed (`diff -ru <work>/base <work>/removal/<n>`), for the
   user to remove from the sources or keep; a "not working" one as a rule to make more specific in the
   next review; the ones left out in step 3; the cost as in the review's Step 5. A rule the
   user removes is marked removed by the next check. The extracts in TMPDIR are deleted after
   the report.
