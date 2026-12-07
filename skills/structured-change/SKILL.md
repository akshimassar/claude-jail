---
name: structured-change
description: Make a change the user requested in steps (Spec, Tests, Architecture, Code), each reviewed, with the user's approval where it matters.
disable-model-invocation: true
---

# Structured change

Follow these steps to make the change the user requested.

## Specification

A specification (spec) describes an interface: what it takes as input, what it outputs, and the
semantics of each action. Every program we maintain has someone who uses it — our clients: other
code using our library, another service making requests to our service, a user running our CLI
program, and so on. The spec is the contract with them (the users). It does not include details
that are not visible to them or that do not affect the results they see in any way.

For example, if an error is returned and it is important for a client to distinguish between
types of errors, the spec describes those types and guarantees that the appropriate one is
returned. It can still include fields that are informational only, like an error message: the
spec does not specify what the message looks like, and clients should not rely on it, e.g. by
parsing or matching it. Responses can also have extra fields that the spec does not describe or
even name.

## Types of changes

There are three main types of changes:

1. **Feature**: changes the spec.
2. **Bug fix**: makes the real behaviour comply with the spec.
3. **Refactoring**: changes the code without changing the spec.

A change is not always of one type only. A feature or a bug fix can also improve the architecture
of the code it touches. This is fine and even encouraged: the user rarely finds time for a pure
refactoring, so improving the overall structure and quality of the code is best done along with
other changes. A refactoring can also fix a bug as a side effect of the refactoring itself.

If the change request can be cleanly separated into two smaller independent ones, or its scope
is big and it can be separated into consecutive (dependent) steps, prefer to do that: propose
the separation to the user and wait for an answer.

## Implementation

### Self-review

The spec, tests and architecture steps end with a self-review, done with the intermediate
self-review skill (`intermediate-self-review`). Pass it the step's questions, and whether the
user's approval is required.

### Step 1: Spec

Update the spec according to the behaviour in question. Describe only the affected area, not
the full spec. If there is no spec for that area yet, add it at this step. If the change is a
bug fix in a grey area of the existing spec, clarify the spec.

1. Update the spec, if needed.
2. Self-review, with the user's approval required. Questions:
   1. Does the spec fully reflect the behaviour the user expects?
   2. Does it have any unnecessary details?
   3. Can the spec be improved or simplified?

   For the approval, give the user a command to see the diff, e.g. `git diff`, rather than
   showing the diff itself. If the change is large, also provide a summary: a condensed,
   semantic version of the change.

### Step 2: Tests

The tests check the contract described in the spec, not implementation details. For a bug fix,
write a test that hits the bug: it fails before the fix and passes after it.

1. Write the tests.
2. Self-review, with the user's approval required only when something is questionable.
   Questions:
   1. Do the tests cover the entire spec in the affected area? For a bug fix, the affected area
      is the bug itself.
   2. Do the tests also check unspecified or excessive details?

> TODO: exceptions, e.g. the user specified that no tests are involved.

### Step 3: Architecture

1. Determine the architecture and interfaces of the change: which layers of abstraction are
   involved, and where the change, or the refactoring, belongs. The result is not excessively
   detailed.

   For a bug fix, the architecture addresses the root cause of the problem at the right depth,
   not a symptom with a temporary fix. Special cases added on top of shared code are a sign that
   the fix is not deep enough: prefer a simpler, more general change to the underlying mechanism
   over adding special cases.
2. Self-review, with the user's approval required. Questions:
   1. Does the proposed architecture break abstraction layers?
   2. Can it be reworked into a better, cleaner architecture?
   3. Can it be simplified?
   4. Does it have too many or too few abstraction layers?
   5. Does the change involve multiple architecture levels? Does it mix concerns of different
      architecture levels?
   6. Does it need a compensating change in an unrelated place?
   7. Do the names of the interfaces make it apparent and unequivocal what each of them does?
   8. Does it address the problem at the right depth, or does it patch a symptom?

### Step 4: Code

1. Change the code according to the established architecture.
2. Review by an independent agent: stage the changes and start the independent code review
   agent (`independent-code-review`), which reviews them with a fresh context. On the verdict
   EDIT, look at the types of the defects found:
   1. If there is an architecture defect, present the findings to the user and wait for their
      decision.
   2. Otherwise, rework the code and run the review again. If the second review still gives
      EDIT, stop and ask the user to decide.

   On COMMIT, apply the suggestions you agree with and list the ones you skipped for the user.
