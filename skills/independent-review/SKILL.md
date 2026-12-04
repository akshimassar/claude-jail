---
name: independent-review
description: Review changes with the independent code review agent; argument (optional) is passed to git diff, default the staged changes.
argument-hint: "[git diff arguments, e.g. HEAD~2..HEAD or main...feature -- path]"
disable-model-invocation: true
---

# Independent review

Start the independent code review agent (`independent-code-review`), which reviews the changes
with a fresh context, and pass it nothing beyond the prompt below.

Arguments: `$ARGUMENTS`

1. With no arguments, the prompt is exactly: Review the staged changes.
2. Otherwise it is exactly: Review `git diff <arguments>`. with the arguments as given, not
   reworded or completed.

When it finishes, show the user its findings and verdict in full, then stop. Don't change any
files or propose fixes; the user decides what to do next.
