---
name: structured-change
description: Make a change to software (code and its interfaces) that the user requested in steps (Brief, Spec, Tests, Architecture, Code, Report, Commit), each reviewed: the user agrees the Brief, the rest runs on the recommended choices and is reported at the end. Only for software development, not for other kinds of changes (documents, configuration of devices or services, plans). Do not use unless explicitly asked.
---

# Structured change

Follow these steps to make the change the user requested.

This procedure is for software development only: changes to programs and their
interfaces. Don't use it for other kinds of changes.

## Specification

A Specification (Spec) describes an interface: what it takes as input, what it outputs, and the
semantics of each action. Every program we maintain has someone who uses it, its Clients: other
code using our library, another service making requests to our service, a person running our CLI
program, and so on. The Spec is the contract with the Clients. It does not include details
that are not visible to them or that do not affect the results they see in any way.

For example, if an error is returned and it is important for a Client to distinguish between
types of errors, the Spec describes those types and guarantees that the appropriate one is
returned. It can still include fields that are informational only, like an error message: the
Spec does not specify what the message looks like, and Clients should not rely on it, e.g. by
parsing or matching it. Responses can also have extra fields that the Spec does not describe or
even name.

## Types of changes

There are three main types of changes:

1. **Feature**: changes the Spec.
2. **Bug fix**: makes the real behaviour comply with the Spec.
3. **Refactoring**: changes the code without changing the Spec.

A change is not always of one type only. A Feature or a Bug fix can also improve the architecture
of the code it touches. This is fine and even encouraged: the user rarely finds time for a pure
Refactoring, so improving the overall structure and quality of the code is best done along with
other changes. A Refactoring can also fix a bug as a side effect of the Refactoring itself.

If the change request can be cleanly separated into two smaller independent ones, or its scope
is big and it can be separated into consecutive (dependent) steps, prefer to do that: propose
the separation to the user and wait for an answer.

## Implementation

### The user's part

The user agrees the Brief. After that the change runs to the end without the user's approval
of the single steps; the user gets a Report (step 6) and approves it, and the change is
committed (step 7).

1. Where a step leaves a point open (a detail of the Spec, how to test something, a choice
   in the architecture), take the option you'd recommend and note it for the Report: the
   options and why this one.
2. The exception is a point that is costly to get wrong (hard to undo, or expensive to change
   once Clients rely on it) or that has no clearly best option. Right after the Brief is
   agreed, think the Spec, Tests and Architecture steps through far enough to find these
   points, and ask them in one round with the question tool (AskUserQuestion): short
   questions, each with the recommended option first and marked as such. A point of this
   kind that comes up only later is asked the same way when it comes up.

### Skipping steps

Decide by yourself which steps the change needs, and tell the user in one line which ones
you skip and why:

1. Brief: never skipped. For a small change, or one that does not touch the Spec, it is a
   sentence or two.
2. Spec and Tests: skipped when there is nothing to change in them.
3. Architecture: skipped when the change is small: it adds no new actors or interfaces and
   leaves no design choice open, so the architecture is plain from the diff. Go straight to
   the Code step; its independent review covers the architecture too.

### Self-review

The Spec, Tests and Architecture steps end with a Self-review, done with the intermediate
self-review skill (`intermediate-self-review`). Pass it the step's questions, and that the
user's approval is required only when something is questionable.

### Step 1: Brief

The Brief says in plain words what the change does for the Clients of the program: what it
does, the guarantees they rely on, and who it is for. It can name inputs and outputs in plain
words ("takes a list of blob ids"), but not the technical details: exact formats, limits,
codes. This step is where we reach a shared understanding of the change with the user; the
Spec step adds the details on top of it.

When the change does not touch the Spec (a Refactoring, or a Bug fix within the existing
Spec), the Brief is about the work itself: what is being changed.

The Brief also gives the Rationale: why we are making the change, i.e. what caused it. It is
formulated here, before the change is made, and the commit message takes it from here. State
it whenever it is not obvious: a plain Bug fix needs none, but a change in an algorithm or in
semantics that some Client needs does, naming the Client and the need. If the Rationale is
not obvious and you don't know it, ask the user; don't make one up. Note the reference of
the task (a ticket or issue) too, if there is one.

1. Reach a shared understanding of the change with the user. If the user described the change,
   start from it and keep close to their wording, with only small corrections. Ask only about
   what the Brief itself has to settle; leave the detailed questions to the Spec step.
2. While preparing the Brief, look how the program is tested: an established way (a test
   suite, CI, a documented command) or none. The Tests step needs it.
3. Write the Brief and get the user's approval. Once agreed, it stays in that shape: the
   Spec adds the details in sections below it, not in the Brief. A Brief about the work
   itself (the Spec is not touched) is only shown to the user; go on without waiting, unless
   you had to ask for the Rationale.
4. Ask the round of questions described in "The user's part".

### Step 2: Spec

Update the Spec according to the behaviour in question. Describe only the affected area, not
the full Spec. If there is no Spec for that area yet, add it at this step. If the change is a
Bug fix in a grey area of the existing Spec, clarify the Spec.

1. Update the Spec, adding the details below the Brief and leaving the Brief as is. Settle
   every point the Brief leaves open or that can be read more than one way (inputs, outputs,
   edge cases, errors, what stays out of scope) as "The user's part" says.
2. Self-review. Questions:
   1. Does the Spec fully reflect the behaviour the user expects?
   2. Does it have any unnecessary details?
   3. Can the Spec be improved or simplified?

### Step 3: Tests

The tests check the contract described in the Spec, not implementation details. For a Bug fix,
write a test that hits the bug: it fails before the fix and passes after it.

How the tests are done:

1. If the program has an established way of testing, use it without asking.
2. If it has none, ask the user how the change should be tested, with the question tool and
   the way you'd recommend; "no tests" is a valid answer. Ask it in the round after the
   Brief when that round takes place, otherwise at the start of this step.
3. If the way of testing can't cover a part of the change, tell the user when you find
   that out, and again in the Report. Don't build new test infrastructure on your own.

Then:

1. Write the tests.
2. Self-review. Questions:
   1. Do the tests cover the entire Spec in the affected area? For a Bug fix, the affected area
      is the bug itself.
   2. Do the tests also check unspecified or excessive details?

### Step 4: Architecture

1. Determine the architecture of the change: the layers of abstraction involved, the actors
   on each layer (the modules, types, functions, services or files that do something or have
   something done to them), and how they interact: who calls whom, and what passes between
   them. Name each layer, actor and interaction with the term the code or its domain already
   uses; where there is none, propose one. Decide where the change, or the Refactoring,
   belongs.

   For a Bug fix, the architecture addresses the root cause of the problem at the right depth,
   not a symptom with a temporary fix. Special cases added on top of shared code are a sign that
   the fix is not deep enough: prefer a simpler, more general change to the underlying mechanism
   over adding special cases.
2. Settle every choice that the code and the Spec leave open as "The user's part" says.
3. Write the architecture down in the code as interfaces: the signatures of the new or
   changed functions, types and modules, each with a short comment on what it does, and leave
   the bodies unimplemented.
4. Self-review. Questions:
   1. Does the proposed architecture break abstraction layers?
   2. Can it be reworked into a better, cleaner architecture?
   3. Can it be simplified?
   4. Does it have too many or too few abstraction layers?
   5. Does the change involve multiple architecture levels? Does it mix concerns of different
      architecture levels?
   6. Does it need a compensating change in an unrelated place?
   7. Do the names of the interfaces make it apparent and unequivocal what each of them does?
   8. Does it address the problem at the right depth, or does it patch a symptom?

### Step 5: Code

1. Change the code according to the established architecture.
2. Review by an independent agent: stage the changes and start the independent reviewer agent
   (`independent-reviewer`), which reviews them with a fresh context, against the Brief and the
   Spec, with a copy of the repository as the context, made as the independent review skill
   (`independent-review`) describes. On the verdict REJECT, look at the types of the
   findings:
   1. If there is an architecture defect or insufficient information, present the findings to
      the user and wait for their decision.
   2. Otherwise, rework the code and run the review again. If the second review still gives
      REJECT, stop and ask the user to decide.

   On APPROVE, apply the suggestions you agree with and note the ones you skipped for the
   Report.

### Step 6: Report

Present the result to the user and get their approval:

1. What was done, and a command to see the diff, e.g. `git diff`, rather than the diff
   itself. If the change is large, also a summary: a condensed, semantic version of the
   change.
2. Each choice made on your own recommendation: the options and why this one.
3. The steps skipped, and why.
4. What the tests don't cover.
5. The verdict of the independent review and the suggestions you did not apply.

### Step 7: Commit

Commit the change once the user approves the Report. The message has these parts, in the
form the project's own conventions give them:

1. Title: what is done.
2. Description: a very brief account of the change, usually the first sentence of
   the Brief.
3. Rationale: why the change is made, taken from the Brief. Left out when it is obvious.
4. The reference of the task, if there is one.

