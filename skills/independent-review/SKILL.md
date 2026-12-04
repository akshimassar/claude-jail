---
name: independent-review
description: Review changes with the independent code review agent; the argument describes in words which changes; asks when none is given.
argument-hint: "[which changes, in words, e.g. the last two commits, my uncommitted changes in skills/]"
disable-model-invocation: true
---

# Independent review

Start the independent code review agent (`independent-code-review`), which reviews the changes
with a fresh context, and pass it nothing beyond the prompt below.

Which changes: `$ARGUMENTS`

1. With no description, ask the user which changes to review and wait for the answer.
2. Work out from the description which changes are meant, looking at the repository
   as needed (`git log`, `git status`, branches), and turn them into arguments for `git diff`
   (e.g. `--cached` for the staged changes, `HEAD~2..HEAD`, `<hash>^!`, `main...feature`,
   `HEAD -- skills/`). Check with
   `git diff --stat <arguments>` that they cover what was described. If the description fits
   more than one set of changes, or the check shows no changes, ask the user and wait. The
   prompt is then exactly: Review `git diff <arguments>`.

When it finishes, show the user the `git diff` arguments used, with the commits they cover (short
hash and subject), and the agent's findings and verdict in full, then stop. Don't change any
files or propose fixes; the user decides what to do next.
