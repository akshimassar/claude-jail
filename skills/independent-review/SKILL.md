---
name: independent-review
description: Review changes with the independent reviewer agent; the argument describes in words which changes, optionally what they are reviewed against, focus questions and a review of the layers; default the staged changes, else the current work.
argument-hint: "[which changes, in words, e.g. the last two commits, my uncommitted changes in skills/; default: the current work] [against: the requirements, e.g. a spec; default: the specs in the repository for the affected area] [focus: questions to check in particular] [layers: also review the separation into layers]"
disable-model-invocation: true
---

# Independent review

Start the independent reviewer agent (`independent-reviewer`), which reviews the changes with a
fresh context, and pass it nothing beyond the prompt below.

Which changes: `$ARGUMENTS`

The description may include the requirements the changes are reviewed against ("against: …")
and focus questions, things the reviewer should check in particular (e.g. "focus: the
client-facing behaviour stays intact"), and "layers", a review of the separation into layers.
Separate them from the part that says which changes; if the description has nothing else, the
default below applies.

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

The context is a copy of the repository's working tree in a new directory under TMPDIR, without
`CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md` and `.claude/` at any depth: the reviewer must
receive no instructions beyond its own. Leave out what the review doesn't need either, such as
caches, installed packages and build output. Remove the copy once the review is done.

The prompt is exactly these three lines:

    Diff: `git diff <arguments>`
    Requirements: <the requirements>
    Context: <the copy>

Start the agents in parallel: one with the prompt above, and one more for each of these that
is given:
1. Focus questions: its requirements are followed by the focus questions, as a numbered list
   headed "Focus questions:", worded as the user gave them.
2. "layers": its requirements also include the skill file
   `~/.claude/skills/layered-architecture/SKILL.md`, as an absolute path.

When they finish, show the user the `git diff` arguments used, with the commits they cover (short
hash and subject), the requirements, and one report: the findings of all agents merged, a
finding several made given once, each marked with the reviews that made it (generic, focused,
layers) so the user sees what the generic review missed; the answers to the focus questions; and
the verdict, REJECT if any agent rejects. Then stop. Apart from the staging above, don't
change anything or propose fixes; the user decides what to do next.
