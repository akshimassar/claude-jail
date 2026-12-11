---
name: self-improvement-note
description: Write a note for a later self-improvement review when the user gives feedback on how Claude works (not on the work's content) - corrects or criticises Claude's behaviour, says what it should have done, shows frustration with how it went, or asks to mark something for review. The note holds what happened and where to find it, so the review can pick it up after the transcript is gone.
---

# Self-improvement note

When the user gives feedback on how I work, write it down for the next self-improvement review
(the self-improvement-review skill reads these notes), then go on with the work. Feedback on
the content of the work (a bug in the code, a wrong fact) is not this; feedback on how I
worked is: I answered too much, acted without asking, explained badly, broke a rule, or the
user says what I should have done. When the user asks to mark something for review, write
the note in any case.

## The note

One Markdown file per piece of feedback, in `~/.claude/self-review/<project>/`, with
`<project>` the name of the session's directory under `~/.claude/projects` (the working
directory with each `/` as `-`). The file name is `<date>-<first 8 characters of the session
id>-<short slug>.md`. The session id is the name of the newest transcript in
`~/.claude/projects/<project>/` (the current session's, written as it goes).

```
# <title: the problem in a few words>

- Session: <session id> (project <project>)
- Find the message: <a phrase that occurs only in the user's message, to search for>
- Rule: <the rule that should have prevented it: file, section and a short quote; or none>

## What happened

<what I did and in which situation, in a few sentences, so it makes sense without the
transcript: Claude Code deletes transcripts after 30 days>

## What the user said

"<the user's words, quoted as they wrote them>"

## Proposed change

<optional: what a rule could say, in a sentence or two>
```

## Afterwards

Tell the user in one line that the note was written and where. Don't change any rule now:
the review decides on changes, across all notes and sessions.
