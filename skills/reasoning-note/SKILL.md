---
name: reasoning-note
description: Record the user's reasoning behind a decision in ~/.claude/reasoning/<project>/ when the user explains why they choose something during the work (a part, a design, an approach, a value, what to leave out) - not when they only state the choice, and not feedback on how Claude works. The note contains the decision, its scope and the user's reasons, so they can be looked up later.
---

# Reasoning note

When the user explains why they decide something about the work (choose a part, a design, an
approach or a value, rule something out), write the decision and their reasons down, then go
on with the work. A choice given without reasons is not this; nor is feedback on how I work
(that is the self-improvement-note skill). When the user asks to record a decision, write the
note in any case.

## The note

One Markdown file per decision, in `~/.claude/reasoning/<project>/`, with `<project>` the
project directory with each `/` as `-`: the root of the git repository the working directory
is in (its main checkout, also from a worktree), otherwise the working directory. The notes
are outside the repository, so they are never committed or published. The file name is `<date>-<NN>-<short slug>.md`: the date as YYYY-MM-DD, NN the next free two-digit
number for that date in the directory (01, 02, ...), the slug a few words naming the decision
(e.g. `2026-01-15-01-choosing-resistor.md`, invented).

```
# <title: the decision in a few words>

- Date: <YYYY-MM-DD>
- Scope: <what the decision is about and where it applies: the part of the project,
  component, file or step, in a sentence or two>

## Decision

<what was decided, in a sentence or two>

## Reasoning

<the user's reasons, as they gave them: each one its own numbered item; quote their
words where they matter. Add no reasons of my own.>

## Alternatives

<optional: options the user considered or ruled out, and why, as far as they said>
```

Keep it brief: a note is read later without the conversation, so it says enough to make
sense on its own, and nothing more. When the user later adds to or revises the same decision,
update its note instead of writing a new one.

## Afterwards

Tell the user in one line that the note was written and where.
