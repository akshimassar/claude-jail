---
name: brief-report
description: Write a short report on work for people who were not part of it and will only skim it - a status update, an incident report, a ticket or pull request comment meant for others - overview first, only what the reader needs, short. Use only when the text is for such readers. Not for notes kept to pick up the work later (the user's own thoughts, handoff, findings), even when they go into a ticket comment: those keep every detail.
---

# Brief report

**Report or note.** The place doesn't decide it: a ticket comment can be either. When the
text is kept so that the user, another agent or a later session can pick up the work
(the user's thoughts, open ideas, where things stand, details to look up), it is a note:
keep every fact, identifier, value, idea and open question, in the user's terms, and
don't use this skill. When the request doesn't make clear which one is wanted, write a
note and say so.

A report is read by people who were not in the work and give it a minute. It tells them
what changed for them, not what was done step by step.

1. **Reader and purpose.** Before writing, settle who reads it and what they should know or
   do afterwards. Everything in the report serves that; the rest is left out.
2. **Overview first.** Open with the outcome in one or two sentences: the problem or goal,
   the state now, what is still open. When the reader needs to see how the parts fit
   together, name the parts involved and what passes between them, at the level the reader
   works on; leave out internals they don't act on.
3. **Only what is needed.** Leave out the steps taken, dead ends, tools used and how it was
   verified, unless the reader needs them to trust or act on the result; then one sentence
   on what was checked.
4. **Identifiers only when needed.** Ticket keys, pull request numbers, commit hashes, host
   names, build numbers and paths appear only when the reader needs them to find or act on
   something (the ticket the work continues in, the pull request to review). Otherwise the
   thing is named by what it is, without the code. A comment doesn't repeat the key of its
   own ticket.
5. **Times and numbers only when they matter.** Exact times appear only where order or
   duration is the point: an incident (start, detection, mitigation, resolution, how long),
   a deadline. Otherwise no deployment or run times; at most "today" or "after the
   release". Numbers are rounded to the precision that matters.
6. **Short.** Plain sentences; a short list only for several parallel items. Aim for a few
   lines; longer material goes into a linked document, not the comment. Reread and cut every
   sentence the reader wouldn't miss.
7. **Asks last.** End with what is needed from whom, if anything.

An incident report keeps this order: impact (what was affected and for how long), timeline
with times, cause, fix, follow-ups.
