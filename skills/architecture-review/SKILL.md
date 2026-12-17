---
name: architecture-review
description: Review the architecture of changes (Layers, Interfaces, names) with the independent reviewer agent against the skills layered-architecture and ubiquitous-language, and rework them by its findings, up to three rounds. Use when a change's architecture is settled and written down (interfaces, signatures, a design) and should be checked before further work depends on it, e.g. by the Architecture step of the structured-change skill.
argument-hint: "[which changes, in words; default: the staged changes] [against: the requirements, e.g. a Brief and a Spec]"
---

# Architecture review

Changes: `$ARGUMENTS`

1. Work out which changes are meant and the requirements, as the independent review skill
   (`independent-review`) describes; without a description, the staged changes.
2. Start one independent reviewer agent (`independent-reviewer`) with the prompt made as
   `independent-review` describes, except:
   1. The context is the project's working directory, not a copy.
   2. The requirements are followed by the skill files of `layered-architecture` and
      `ubiquitous-language` (in `~/.claude/skills/`, as absolute paths), and by these focus
      questions:
      1. Can the architecture be reworked into a better, cleaner one?
      2. Can it be simplified?
3. On REJECT, rework the changes by the findings you agree with, stage them, and review
   again: up to three rounds in all.
4. Ask the user, and wait for the answer, about: a finding you are not sure about, a finding
   that needs a choice the requirements leave open, and a REJECT after the third round.
5. When done, report the verdict of the last round, the findings applied, and the ones
   skipped with the reason.
