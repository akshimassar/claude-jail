---
name: intermediate-self-review
description: Review the result of a work step against a given list of questions, rework it for up to 3 rounds, and ask the user when doubts remain or approval is required. Use when a procedure says to run an intermediate self-review.
---

# Intermediate self-review

Arguments, given by the step that runs the review:

1. The questions to ask about the result of the step.
2. Whether the user's approval is required: always, or only when something is questionable.

Procedure:

1. Review the result of the step by asking yourself each of the questions.
2. If the review finds something to correct, go back to the start of the step, make the
   corrections and review again, up to 3 rounds.
3. Stop and ask the user to decide when the same area is questioned more than once, when doubts
   remain, or when issues remain after 3 rounds.
4. If the user's approval is always required, present the result to the user and continue only
   once the user approves it.
