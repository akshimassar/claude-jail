---
name: autonomous
description: Run a task without stopping for the user - a described change, or another skill such as structured-change. The user is interviewed once at the start; after that every approval the user would give is replaced by the independent reviewer agent, and the run ends with commits in a worktree of its own and a Report.
argument-hint: "<the change, in words, or the skill to run with its argument>"
disable-model-invocation: true
---

# Autonomous run

Instruction: `$ARGUMENTS`

The user takes part only in the interview at the start. After it, don't stop for the user:
keep working until the result is approved or the run gives up (step 3). With no user to steer,
doing things right (a proper root cause fix, clean architecture, no special cases) weighs even
more than in interactive work.

## Step 1: Interview

Settle with the user, in one go, everything the run would otherwise stop to ask:

1. The instruction itself, where it can be read more than one way.
2. What the instruction or the skill to run would have the user agree or decide. For
   `structured-change`: the Brief and its round of questions on costly points.
3. Focus questions: what the reviews should check in particular. Propose them from the
   instruction, and let the user change them.

Write it down in the project being changed (the top of its git repository, else the working
directory), in a run directory `.claude/autonomous/<date>-<NN>-<slug>/`: the date as
YYYY-MM-DD, NN the next free two-digit number for that date, the slug a few words naming the
task. It holds:

1. `record.md`: the instruction, the agreed Brief or description of the change, and the user's
   decisions, in their words where they matter.
2. `focus.md`: the focus questions, as a numbered list.

Show both to the user, and start the run once the user agrees. This is the last stop.

## Step 2: Worktree

In a git repository, work in a git worktree and branch of your own, from the current commit,
and commit the run directory there first. Outside a git repository, work in place.

## Step 3: Work

Follow the instruction, or the skill it names. Wherever it or a rule would have you wait for
the user:

1. **A question or a choice:** take the option you'd recommend, and note it for the Report: the
   options and why this one.
2. **An approval of something the run produced** (a Spec, an architecture, code, a Report):
   commit it in the worktree and have it reviewed by the independent reviewer agent
   (`independent-reviewer`), two of them in parallel:
   1. generic: `Requirements:` the path of `record.md`, and of the layer the work implements
      if there is one (e.g. the Spec, for code);
   2. focused: the same, plus the path of `focus.md`.

   `Diff:` the `git diff` of the commit; `Context:` a copy made as the independent review skill
   (`independent-review`) describes. Merge the two reports; the verdict is REJECT if either
   rejects.

On APPROVE, go on. On REJECT, rework and have it reviewed again. After 3 rejected rounds of the
same step, stop the run: commit what is there and go to step 4 with the open findings.

A finding of insufficient information is a defect of a description:

1. About what the run wrote (a Spec, an interface): complete that description and review again.
2. About `record.md`: the gap is in the user's intent, which only the user can fill. Assume the
   answer you'd recommend, add it to `record.md` marked as an assumption, and go on.

Actions that the rules allow only on the user's direct request (posting publicly, deleting
what you didn't create, Home Assistant, the printers) are not done; note them for the Report.

## Step 4: Report

Write `report.md` in the run directory, commit it, and show it to the user:

1. The outcome: approved, or where the run stopped and the open findings.
2. What was done: the branch, its commits, and a command to see the diff.
3. Each choice made on your own recommendation, and each assumption about the user's intent.
4. The verdicts of the reviews, and the suggestions not applied.
5. What was not done for lack of the user's request, access or resources.

Don't merge the branch: the user decides.
