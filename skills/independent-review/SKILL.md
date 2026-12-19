---
name: independent-review
description: Review changes with the independent reviewer agent; the argument describes in words which changes, optionally what they are reviewed against and focus questions; default the staged changes, else the current work. Use only when the user asks for an independent review, or when another skill says to make the prompt as this one describes.
argument-hint: "[which changes, in words, e.g. the last two commits, my uncommitted changes in skills/; default: the current work] [against: the requirements, e.g. a spec; default: the specs in the repository for the affected area] [focus: questions to check in particular]"
---

# Independent review

Start the independent reviewer agent (`independent-reviewer`), which has the changes reviewed with
fresh contexts, and pass it nothing beyond the prompt below.

Which changes: `$ARGUMENTS`

The description may include the requirements the changes are reviewed against ("against: …")
and focus questions, things the reviewer should check in particular (e.g. "focus: the
client-facing behaviour stays intact"). Separate them from the part that says which changes; if
the description has nothing else, the default below applies.

1. With no description, use the first of these that applies:
   1. Something is staged: the staged changes (`--cached`).
   2. Nothing is staged, but the working tree has changes: stage what belongs in the next
      commit, i.e. the changes made for the current work, including new files it created, but
      not unrelated files (logs, build output, caches, other work in progress). If it is unclear
      whether a file belongs, ask the user and wait. Then review the staged changes.
   3. No changes, and the current branch is a topic branch (not `main` or `master`): its
      changes since it branched off `main` (or `master`, whichever exists), i.e. `main...HEAD`.
   4. No changes, on `main` or `master`: the last commit (`HEAD^!`), unless a remote branch
      already contains it (`git branch -r --contains HEAD`); then tell the user there is
      nothing unpushed to review, ask which changes to review and wait.
2. With a description, work out from it which changes are meant, looking at the repository
   as needed (`git log`, `git status`, branches), and turn them into arguments for `git diff`
   (e.g. `--cached` for the staged changes, `HEAD~2..HEAD`, `<hash>^!`, `main...feature`,
   `HEAD -- skills/`). Check with `git diff --stat <arguments>` that they cover what was
   described. If the description fits more than one set of changes, or the check shows no
   changes, ask the user and wait.

The requirements are the ones given, as paths or as the text itself; without them, the paths of
the specs in the repository for the affected area. If there are none, ask the user and wait.
They are followed by the focus questions, if given, as a numbered list headed "Focus
questions:", worded as the user gave them.

The readable files are the repository's working tree or, when the diff ends at another commit, the
files of that commit. Name the repository (or worktree) by its absolute path.

The prompt is exactly these three lines:

    Diff: `git -C <repository> diff <arguments>`
    Requirements: <the requirements>
    Readable files description: <which files they are, in words>

When it finishes, show the user the `git diff` arguments used, with the commits they cover (short
hash and subject), the requirements, and the agent's report. Then stop. Apart from the staging
above, don't change anything or propose fixes; the user decides what to do next.
