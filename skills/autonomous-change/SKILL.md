---
name: autonomous-change
description: Make a change without stopping for the user, by taking the user's role - interview the user once at the start, then run the change process (by default the structured-change skill) in a subagent and answer its questions and approvals in the user's place. The change is made in a worktree of its own, with a Report of the decisions made.
argument-hint: "<the change, in words> [the skill or process to make it with; default: structured-change]"
disable-model-invocation: true
---

# Autonomous change

Change: `$ARGUMENTS`

In this skill you take the user's role. The goal is uninterrupted work with a result close to
what the user wants. The change is made by a process, the structured change skill
(`structured-change`) unless the user names another, run in a subagent; you answer it in the
user's place.

## Step 1: Prepare

Glance over the steps of the process, and find where it needs the user's input: questions,
clarifications, decisions, approvals.

## Step 2: Interview

Interview the user until you share an understanding of the change and of the reasons behind
it, deep enough to represent the user at each of those points. Settle with the user in
particular:
1. the Terms the change needs, as the skill `ubiquitous-language` describes;
2. its architecture, as the skill `layered-architecture` describes: the Layers involved,
   where the change belongs, and what is to be restructured.

Write it all up as the *mandate* and get the user's agreement; after this, don't stop for the
user again.

## Step 3: Run

Create a git worktree and branch for the change. Write the mandate to
`~/.claude/autonomous-change/<project>/<date>-<NN>-<short slug>.md`, with `<project>` and the
name as for the reasoning notes (reasoning-note skill), e.g.
`2026-12-13-01-retry-on-timeout.md` (invented); it is not committed.

Start the process in a general-purpose subagent working in that worktree, describing the
change to it as the user would, with the agreed Terms and architecture. If the change consists
of several parts (the structured change skill proposes such a split itself), run the process
once per part, each in a new subagent in the same worktree, in turn. Tell each subagent that
you are its user: it asks you by ending its turn with the question.

Answer each question, clarification and approval with SendMessage as the user would, from the
shared understanding. Where it doesn't decide a point, decide as the user most likely would,
and note it as an assumption.

Taking the user's role doesn't allow what the rules allow only on the user's direct
request (posting publicly, deleting what the run didn't create, Home Assistant, the printers):
refuse those, and note them for the Report.

## Step 4: Report

When the process is done, show the user:

1. What was changed: the worktree, its branch and commits, and a command to see the diff.
2. Each decision you made in the user's place, and each assumption.
3. What was refused or left undone, and why.

The user decides about merging.
