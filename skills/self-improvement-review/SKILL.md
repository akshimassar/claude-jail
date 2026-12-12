---
name: self-improvement-review
description: Review saved Claude Code sessions for places where the dialogue went badly (unclear explanations, repeated questions, missing details, frustration, the user saying what Claude should have done), and propose changes to the global CLAUDE.md, the projects' CLAUDE.md files and the skills (or the settings, for a hook or permission rule), each tested by replaying the dialogues it came from; or, in removal mode, test whether the rules earlier reviews added still earn their place. Started by the user only.
disable-model-invocation: true
---

# Self-improvement review

Find where past dialogues went badly because of the instructions Claude follows (the global
CLAUDE.md, the CLAUDE.md files of the session's project and the skills), and produce a changed set of those instructions, each change tested
by replaying the dialogues it came from. The result is written to the working directory; this
skill does not change the installed instructions or their sources.

The work runs in two workflows (Workflow tool, with `scriptPath`), shipped next to this file:
find.js and draft.js (with merge.py and its diffs.py, which draft.js has an agent run). What
each review proposed is kept, with the dialogues it came from, in
`~/.claude/self-review/applied.json` (applied.py), so later reviews can see which changes were
adopted, whether their problems recur, and test the rules again after the transcripts are gone.
The Workflow tool takes a `scriptPath` only under the working directory, so step 1 copies them
into the work directory and they run from there. Starting this skill is the user's opt-in to
them, and the user's say-so to read the saved sessions they name in step 1, and only those, the
CLAUDE.md files of their projects, the notes of those projects, and applied.json.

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
   where there is none). It writes one `<session-id>.jsonl` per session (one JSON record per
   line, a message each; `<session-id>:<line>` is a reference) and `manifest.json` with each
   session's project, its `then` and the batches, one Find agent each. A note's session no
   transcript is given for (outside the range, or deleted) gets the dialogue records the note
   keeps, an excerpt: its manifest entry has `stored` and `first`, the line its records start
   at, and it is in no batch. Into `<work>/base` it copies the global CLAUDE.md, the skills,
   and per project the CLAUDE.md files that load in its working directory
   (`projects/<project>/`, in load order in its `ORDER` file). Into `<work>/then/<commit>/` it
   writes the same, as committed on the repository's main before the session started (by author
   date; project files outside the repository as they are now); a session's `then` names that
   directory, or is null when its current rules apply.
5. See which changes of earlier reviews were adopted: `python3 -I <this skill's dir>/applied.py
   check ~/.claude/self-review/applied.json <work>/base`. A review records its changes as
   candidates, as the user may install them, change them or not; each check looks for every
   change again, so one installed later or a rule put back counts too: a change is adopted
   while at least half of its lines are as it left them in the installed rules (its rule's
   lines there, the lines it removed gone; only lines of 20 characters or more count where it
   has any), and else not adopted, or removed once it was adopted. A change whose files are not
   in `<work>/base` or that has no lines to look for is unchecked. Then `applied.py list
   ~/.claude/self-review/applied.json` gives the adopted ones, for Find.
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
manifest. It finds the incidents per batch, each with its kind (how the user reacted), its
cause (what Claude did wrong, in a few words) and the adopted change whose problem it repeats,
if any, and in the open sessions without kinds; marks an incident found again at the same
Claude turn (the open sessions are in batches too) with `same`, so it counts as one occurrence;
groups duplicates and related ones, names each group's cause, the same name for groups that
share it, and tags the notes that repeat an adopted change's problem; counts the recurrences
per adopted change in occurrences, only in sessions started after the last session the review
that recorded it covered, and in notes written on a later day than that, as a note's name has its
date only (`recurrences`, those before as `earlier`); merges each group into one brief
(problem and fix, a sentence or two each, the destination of the fix: global rule, project
rule, skill, hook or setting, or none, and whether a replay can test it); and keeps only those
worth a change: recurring (two or more sessions or occurrences) or clearly costly, and fixable
by a change with a destination. The briefs come sorted by how many occurrences they merge
(`occurrences`); `causes` counts the occurrences per cause. Write its result to
`<work>/find.json`.

### Step 3: The user's review

Open with the recurrences: per adopted change of an earlier review whose problem came back, in
one line, its title and how many occurrences since the date it was recorded, in how many
sessions (e.g. "Edits beyond asked part: 2 recurrences since 2026-12-11, in 2 sessions"); the
briefs that merge them say how they change that rule. Then the occurrences per cause, most
first, in one line each with its count. Then show the briefs as a numbered list (B1, B2, ...),
each with its title, its cause, how many occurrences it merges, the problem, the proposed fix,
its destination, and "not testable by replay" where a replay can't test it (a fixed turn has to
act on tool output, which replays don't see; such a draft is tested on its good cases only).
Below them, the skipped ones in a shorter list (S1, S2, ...) with the reason, and the batches,
open readings or groups that failed, if any. The user replies by number: comments, corrections,
context on how the change should be shaped, another destination, briefs to drop, skipped ones
to bring back, which briefs are important to them, and which changes they want made whatever
the replays show (a rule they ask for, such as a permission).
Ask about a reply only where it is unclear. Where a reply changes what the problem is or how it
should be fixed, rewrite the brief's problem and fix to match it, so that the tests (the "fixed
since" check too) test what the user means.

### Step 4: Draft, replay, merge

Write the args of `<work>/draft.js` to `<work>/draft-args.json`: `{briefs, baseDir: <work>/base,
workDir: <work>, extractDir, projects, first, then, settingsDir, model, agents, rounds: 3}`,
each brief as `{id, title, problem, fix, cause, destination, testableByReplay, comment,
important, wanted, refs, goodRefs}`, with the user's comment (it takes precedence over the
proposed fix) and `important` true for the briefs the user marked as important and `wanted`
true for the changes they want made whatever the replays show, `projects` as `{session id:
project}`, `first` as `{session id: first}` for the excerpts (`first` above 1) and `then` as
`{session id: then}` from the manifest, `settingsDir` the directory with the sources of Claude
Code's settings (the source repository; `~/.claude` where there is none), and `model` the alias
of the model this session runs on (e.g. opus). Then move each ref and good ref to the start of
its Claude turn, so a replay redoes the whole turn, tool calls included: `python3 -I <this
skill's dir>/turns.py <extract dir> <work>/draft-args.json` (it rewrites the file, dropping refs
that become duplicates). Run draft.js with these args. Replays run as Explore agents, which are
not given the installed CLAUDE.md files, so only the rules under test are in force; the model
keeps them on this session's model rather than the Explore default.

Replays vary between runs, so each test is replayed several times per set of rules (3 with the
current rules, 2 for good cases, 3 with the rules of the session's date and in the final
replay, 2 inside the draft rounds) and decided over the samples, paired with the current rules
on the same reference. Fresh agents replay Claude's turn at the reference, each on its own (one
turn: its tool calls, written out, and its reply; not the rest of the dialogue), and one more
judges all replays of a test with one set of rules, each with separate checks: whether the turn
reaches the test's situation (testable: yes, no, or unsure, as when it depends on tool output a
replay does not see), whether the problem is gone, as the user's comment shapes it, and whether
it brings a new problem; whether the sample passes is derived from these in the script. A
sample not testable, or whose replay or judge failed to run, is not counted, and a test with
fewer than 2 counted samples is unclear. The incident really happened, so a problem test is
reproduced when its problem shows in at least 1 counted sample (a new problem alone doesn't
reproduce it).

A brief whose destination is a hook or setting gets no replays: one agent writes a proposal in
`<work>/drafts/<id>/settings/` (copies of the settings files it changes, with the change, and
any hook script), marked "untested", as Claude Code enforces it rather than Claude reading it;
it stays out of the merge. A brief not testable by replay is tested on its good cases only, so
it is "untested" unless one regresses. A brief with 3 or more refs keeps one of them from the
drafter (one from a session none of the others are from, where there is one): a test only,
left out of the verdict and of what a rework sees, reported as whether the draft generalizes.

For each brief it first replays all its tests with the current rules. When these reproduce none
of its problem tests and at least one clearly doesn't show it (in none of at least 2 counted
samples), it replays the problem tests with the rules of the session's date: the brief is
"fixed since" when those reproduce it (a rule changed since has fixed it), and "not
reproducible by replay" when they don't either (the replay may not reach the situation);
neither is drafted. A brief whose problem tests are all unclear is drafted. A wanted change
skips this check. Otherwise it drafts the change in `<work>/drafts/<id>/` and replays the tests
with it. A problem test the current rules don't reproduce shows nothing and is left out; one
they do is fixed when the draft shows the problem in at most 1 counted sample and less often
than the current rules, and a new problem in fewer than half; a good case (goodRefs) regresses
when the draft fails it in most samples and more often than the current rules. A flaw the
original turn had too, or one the changed rules did not cause, is no new problem. A draft is
good enough when no good case regresses and it fixes at least one problem test: "passed" when
it fixes all that could be decided, "partly passed" otherwise, and "untested" when none could
be. A draft that is not is reworked, only in what its problem is about, up to 3 rounds, and
kept marked "not passed" after that; it stops as "not fixable by text" after 2 rounds that fix
no problem test while the problem still shows, as sharper wording rarely helps then (the
destination or the test is wrong). Drafts and reworks word a rule as a concrete behaviour, say
what to do, give a one-clause reason, and use no emphasis (IMPORTANT, MUST, capitals), which
makes Claude over-apply a rule. An important brief gets one more round, and a review of the
drafted rule (wording, fit with the rules around it, the user's comment) that may rework it,
once its draft is good enough or after its last round; a reworked draft is tested again.

Then the good-enough drafts and the wanted ones are merged, the important ones first: merge.py
copies the current rules to `<work>/merged` and patches each draft's diff onto them in turn
(`patch --fuzz=0 --forward`): a hunk applies where its context is there unchanged, also moved
by lines added above it; one whose context a draft patched before it changed is rejected into
`<work>/merge/<id>.rej`, and so are all of a draft's hunks in a file where an earlier draft
made one of its changes already (patch skips the file); only those go to an agent, which makes
their change by hand. The drafts not merged stay in `<work>/drafts/` for the user. Every test
of the merged drafts is replayed against `<work>/merged`, each reported against its last draft
round as recovered, regressed or unchanged. Meanwhile one agent trims the merged rules into
`<work>/rules` for excessive, overlapping and conflicting rules, keeping the important changes'
effect first, and offsets the lines the changes add by removals where it can (what a new rule
duplicates, wording longer than its rule needs), against a budget of 200 lines for the global
CLAUDE.md. Then only the tests of the briefs whose drafted lines the trim changed are replayed
against `<work>/rules`, each against the final replay; where one regresses, the trim's hunks in
that brief's drafted lines are undone, without replaying again. The trim's hunks in no draft's
lines (changes to the current rules or to the lines of a conflict's hand resolution, `unowned`
in the result) no test is sure to reach: they go to the user. Write its result to
`<work>/draft.json`, and the diffs, run in `<work>`: `diff -ru base rules > rules.patch` (the
whole change) and `diff -ru merged rules > trim.patch` (the trim). Where the trim failed, or
merge.py could not list its hunks, draft.js removes `<work>/rules` (`merge.py untrim`), so a
half-done trim isn't taken for the result: the result is `<work>/merged`, diffed against base
the same way. Where that removal failed too, the result has `rulesLeft`: remove `<work>/rules`
by hand before diffing and recording.

To merge again without drafting (another choice of drafts, a merge or trim that failed), run
draft.js with `drafted` (the `drafted` of `<work>/draft.json`, without their `samples`, e.g.
with `python3 -I` and `json`) in place of `briefs`, and `merge`, the ids of the drafts to
merge, where they are not the good-enough and the wanted ones.

### Step 5: Report

1. Per brief: what changed, in which file, the replay results with their counts (e.g. "current
   rules 0/3, draft 2/2" passed), the rounds needed, whether it was merged, the final replay
   with the tests that recovered or regressed against the last round, and, for those "not
   passed", what still goes wrong; whether it generalizes to its held-out ref, apart from the
   verdict; the briefs marked "fixed since" (with the counts of the session's date and the
   current rules), "partly passed", "not passed", "not fixable by text" or "untested" (and why:
   not testable by replay, or a settings proposal, whose diff against `settingsDir` it shows,
   with how to test it by hand). The briefs "not reproducible by replay" go to the user with
   their counts, to decide whether to change a rule all the same (a wanted change in a later
   run) or drop them.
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
   undo (`merge.py rollback` has no option for them: undo them by hand); and the global
   CLAUDE.md's line count before, merged and trimmed (`lines` in the result) against the
   budget of 200 lines.
4. Where the result is: `<work>/rules`, `<work>/rules.patch` and `<work>/trim.patch`, and the
   diff commands.
5. What was not covered: batches or groups that failed, replays that failed to run.
6. The notes it used, which are then moved into `reviewed/` next to them, so the next review
   doesn't take them again.
7. The cost: per workflow, the agents and subagent tokens its completion notice reports, and
   the total, so the skill's scope and settings can be adjusted to it.

Then record the merged changes for later reviews: `python3 -I <this skill's dir>/applied.py
record ~/.claude/self-review/applied.json <work> <extract dir>`. Each goes in as a candidate,
with its title, problem, cause, fix, the rule as it stands in the result, the lines it removed,
the start of the last session the review covered (recurrences count after it), its draft's
diff, its refs and a copy of the extract records they need (from the dialogue's start through
the user's reaction), so its cases outlive the transcripts. The next review's step 1 finds
which were adopted. Say in one line how many were recorded. The extracts in TMPDIR are deleted
after that.

## Removal mode

Run after a model upgrade, together with `/doctor prompt-audit`: whether the rules earlier
reviews added still earn their place, as every line takes a little of Claude's attention and a
newer model may no longer need a rule. Each adopted change with stored cases (the dialogues it
was drafted from, in applied.json) is removed from a copy of the current rules on its own, and
its cases are replayed with and without it. It changes nothing; the user decides.

1. Set up the work directory `self-improvement-review-removal-<date>` in the working directory
   with a copy of draft.js, and the extract directory
   `$TMPDIR/self-improvement-review-removal-<date>`.
2. Write the stored cases as extracts and copy the current rules: `python3 -I <this skill's
   dir>/extract.py <extract dir> --rules <work>/base --cases
   ~/.claude/self-review/applied.json`. Then `applied.py check
   ~/.claude/self-review/applied.json <work>/base`, and `applied.py removal
   ~/.claude/self-review/applied.json` for the adopted changes with cases.
3. Read each one's rule and leave out those that carry what Claude can't know otherwise: facts
   about the user's environment or systems, the user's preferences. Removing them changes
   behaviour the cases may not show. Show the user the list, each with its title, the rule in a
   line, and whether it is tested or left out and why; go on after their reply, with their
   changes.
4. Run draft.js with args `{removal: [the changes to test], baseDir: <work>/base, workDir:
   <work>, extractDir, projects, first, model, agents, k: 3}`, `projects` and `first` from the
   manifest as in the review's Step 4. Per change, one agent writes `<work>/removal/<n>/`, the
   rules without it (where it sharpened an older rule, that rule's wording before), and each
   case is replayed k times with the current rules and with that copy, judged as in the review.
   Per case it is "needed" when the problem shows without the rule, more often than with it;
   "not working" when it shows in most samples with the rule too; "not needed" when it shows in
   none of at least 2 counted samples without it; else "unclear". A change is a removal
   candidate only when every case is "not needed". Write the result to `<work>/removal.json`.
5. Report per change: its status, the counts per case (e.g. "with 0/3, without 0/3"), and for a
   removal candidate what the copy removed (`diff -ru <work>/base <work>/removal/<n>`), for the
   user to remove from the sources or keep; a "not working" one as a rule to sharpen in the
   next review; the ones left out in step 3; the cost as in the review's Step 5. A rule the
   user removes is marked removed by the next check. The extracts in TMPDIR are deleted after
   the report.
