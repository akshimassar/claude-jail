---
name: independent-review
description: Review changes with the independent code review agent; the argument describes in words which changes; default the staged changes, else the current work.
argument-hint: "[which changes, in words, e.g. the last two commits, my uncommitted changes in skills/; default: the current work]"
disable-model-invocation: true
---

# Independent review

Start the independent code review agent (`independent-code-review`), which reviews the changes
with a fresh context, and pass it nothing beyond the prompt below.

Which changes: `$ARGUMENTS`

1. With no description, take the first of these that applies:
   1. Something is staged: the staged changes (`--cached`).
   2. Nothing is staged, but the working tree has changes: stage what belongs in the next
      commit, i.e. the changes made for the current work, including new files it created, but
      not unrelated files (logs, build output, caches, other work in progress). If it is unclear
      whether a file belongs, ask the user and wait. Then review the staged changes.
   3. No changes, and the current branch is a topic branch (not `main` or `master`): its
      changes since it left `main` (or `master`, whichever exists), i.e. `main...HEAD`.
   4. No changes, on `main` or `master`: the last commit (`HEAD^!`), unless a remote branch
      already contains it (`git branch -r --contains HEAD`); then tell the user there is
      nothing unpushed to review, ask which changes to review and wait.
2. With a description, work out from it which changes are meant, looking at the repository
   as needed (`git log`, `git status`, branches), and turn them into arguments for `git diff`
   (e.g. `--cached` for the staged changes, `HEAD~2..HEAD`, `<hash>^!`, `main...feature`,
   `HEAD -- skills/`). Check with `git diff --stat <arguments>` that they cover what was
   described. If the description fits more than one set of changes, or the check shows no
   changes, ask the user and wait.

The prompt is exactly: Review `git diff <arguments>`.

When it finishes, show the user the `git diff` arguments used, with the commits they cover (short
hash and subject), and the agent's findings and verdict in full, then stop. Apart from the staging
above, don't change anything or propose fixes; the user decides what to do next.
