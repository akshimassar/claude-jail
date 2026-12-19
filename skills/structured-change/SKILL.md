---
name: structured-change
description: Make a change to software (code and its interfaces) that the user requested in steps (Vocabulary, Brief, Spec, Tests, Architecture, Code, Report, Commit), each reviewed: the user agrees the Terms and the Brief, the rest is done with the recommended choices and is reported at the end. Only for software development, not for other kinds of changes (documents, configuration of devices or services, plans). Do not use unless explicitly asked.
---

# Structured change

Follow these steps to make the change the user requested.

## Specification

A Specification (Spec) describes an interface: its inputs, its outputs, and the semantics of
each action. Every program has Clients that use it: other code using our library, a service
making requests to ours, a person running our CLI program. The Spec is the contract with them,
and leaves out whatever they can't see or doesn't affect the results they get. For example, if
Clients need to tell error types apart, the Spec guarantees the types; an error message, or a
field the Spec doesn't name, is informational only, and Clients should not rely on it.

## Types of changes

1. **Feature**: changes the Spec.
2. **Bug fix**: makes the real behaviour comply with the Spec.
3. **Refactoring**: changes the code without changing the Spec.

A change can be of more than one type, e.g. a Refactoring that fixes a bug on the way.
Improving the architecture of the code a Feature or a Bug fix modifies is encouraged: the user
rarely finds time for a pure Refactoring.

If the request splits cleanly into independent changes, or into consecutive steps when it is
big, propose the split to the user and wait for an answer.

## Implementation

### The user's part

The user agrees the Terms and the Brief. After that the steps are done to the end without the
user's approval of each one; the user approves the Report, and the change is committed.

1. Where a step leaves a point open (a detail of the Spec, how to test something, a choice
   in the architecture), take the option you'd recommend and note it for the Report: the
   options and why this one.
2. The exception is a point that is costly to get wrong (hard to undo, or expensive to change
   once Clients rely on it) or that has no clearly best option. Right after the Brief is
   agreed, think the Spec, Tests and Architecture steps through far enough to find these
   points, and ask them in one round with the question tool (AskUserQuestion), the
   recommended option first. Such a point found later is asked the same way.

### Skipping steps

Skip Vocabulary, Spec, Tests or Architecture when the change needs nothing there, and tell the
user in one line which ones you skip and why. For a small change, the Brief is a sentence or two.

### Self-review

The Spec and Tests steps end with a Self-review with the intermediate self-review skill
(`intermediate-self-review`): pass it the step's questions, and that the user's approval is
required only when something is questionable.

### Step 1: Vocabulary

Establish the Terms the change needs, as the skill `ubiquitous-language` describes: list the
Concepts the request involves, each with its Term and Scope, and check them against the
Violations. Propose the new and changed Terms to the user together with the Brief, and write
the Brief in them. Record them once the user agrees, creating `TERMS.md` if there is none.

### Step 2: Brief

The Brief says in plain words what the change does for the Clients: what it does, the
guarantees they rely on, and who it is for; no technical details (exact formats, limits,
codes), which the Spec adds. When the change does not modify the Spec, the Brief says what is
being changed.

It also gives the Rationale, what caused the change, whenever it is not obvious: a plain Bug
fix needs none, a change in semantics that some Client needs names the Client and the need. If
you don't know it, ask the user; don't make one up. Note the reference of the task (a ticket
or issue), if there is one.

1. Reach a shared understanding of the change with the user, keeping close to their wording
   with only small corrections. Ask only what the Brief has to settle; the details are for
   the Spec step.
2. Find out how the program is tested: an established way (a test suite, CI, a documented
   command) or none.
3. Write the Brief and get the user's approval; after that it is not changed. A Brief that
   does not modify the Spec is only shown; go on without waiting, unless you had to ask for
   the Rationale or there are Terms to agree.
4. Ask the round of questions described in "The user's part".

### Step 3: Spec

1. Update the Spec of the affected area, adding it if there is none, with the details below
   the Brief. Settle every point the Brief leaves open or that can be read more than one way
   (inputs, outputs, edge cases, errors, what is out of scope) as "The user's part" says.
   For a Bug fix in a case the Spec doesn't define clearly, clarify the Spec.
2. Self-review. Questions:
   1. Does the Spec fully reflect the behaviour the user expects?
   2. Does it have any unnecessary details?
   3. Can the Spec be improved or simplified?

### Step 4: Tests

The tests check the contract in the Spec, not implementation details. For a Bug fix, write a
test that fails before the fix and passes after it.

Use the program's established way of testing. If it has none, ask the user how to test the
change, with the way you'd recommend ("no tests" is a valid answer), in the round after the
Brief if there is one. Don't build new test infrastructure on your own. Whatever the tests
can't cover, tell the user when you find it, and again in the Report.

1. Write the tests.
2. Self-review. Questions:
   1. Do the tests cover the entire Spec in the affected area? For a Bug fix, the affected area
      is the bug itself.
   2. Do the tests also check unspecified or excessive details?

### Step 5: Architecture

1. Determine the architecture of the change, as the skill `layered-architecture` describes:
   the Layers involved, the Actors on each, and the Dependencies between them. Name them as
   the skill `ubiquitous-language` describes. Decide where the change belongs.
   For a Bug fix, fix the root cause in the Layer where it arises; special cases added to the
   code that uses a shared mechanism are a sign the fix is in a Layer above it.
2. Settle every choice that the code and the Spec leave open as "The user's part" says.
3. Write the architecture down in the code as interfaces: the signatures of the new or
   changed functions, types and modules, each with a short comment on what it does, the
   bodies left unimplemented.
4. Stage the interfaces and review them with the architecture review skill
   (`architecture-review`), against the Brief and the Spec.

### Step 6: Code

1. Change the code according to the established architecture.
2. Stage the changes and have them reviewed by the independent reviewer agent
   (`independent-reviewer`), with the prompt made as the independent review skill
   (`independent-review`) describes: against the Brief and the Spec. On REJECT:
   1. If an architecture defect or insufficient information is a reason for it, present the
      findings to the user and wait for their decision.
   2. Otherwise, rework the code and run the review again. If its verdict is still REJECT, stop
      and ask the user to decide.

   On APPROVE, fix the findings you consider worth fixing.

### Step 7: Report

Present the result to the user and get their approval:

1. What was done, and a command to see the diff rather than the diff itself; for a large
   change, also a condensed, semantic summary.
2. Each choice made on your own recommendation: the options and why this one.
3. The steps skipped, and why.
4. What the tests don't cover.
5. The verdict of the independent review, and the findings left as they are, each defect with
   its frequency and consequence.
6. The Terms that came up after the Brief, to be recorded once the user agrees.

### Step 8: Commit

Commit the change once the user approves the Report, with a message in the form of the
project's conventions:

1. Title: what is done.
2. Description: a very brief account of the change, usually the first sentence of the Brief.
3. Rationale, from the Brief, unless it is obvious.
4. The reference of the task, if there is one.
