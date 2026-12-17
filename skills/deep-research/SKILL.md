---
name: deep-research
description: Research a question across many web sources with parallel research subagents and write a sourced report. Use only when the user asks for deep research or a researched report; for a lookup or a few searches, search directly.
---

# Deep research

The session coordinates and does no research itself: researchers search and write notes, a
writer turns the notes into the report. This way search results are not added to the
session's context.

1. **Folder.** Choose a title of 3-6 words, as a folder name without spaces
   (`eu-ai-act-startups`). The folder is `research/<title>/` in the working directory, unless
   the user named another place; it contains `notes/` and `report.md`. It never reuses an
   existing folder. A follow-up on an earlier topic is given a new folder; its writer is given
   the earlier report and notes as background, unless the user asks for an independent redo.
2. **Clarify.** In one question, confirm the folder (its absolute path) and ask about
   anything that would change the research: a term, region, time frame or entity with
   several meanings.
3. **Split.** Split the question into subtopics that don't overlap and together cover it: one
   researcher each, and a second one where an independent point of view matters. Usually 3;
   1 for a single factual question; for a long list of entities, one per group. For a
   follow-up, split only what it adds or what needs re-checking. Name the subtopics to the
   user in one line each.
4. **Research.** Start all researchers in one turn (general-purpose agents, foreground). Each
   prompt contains: the subtopic, its objective, the key questions, the kinds of sources to
   prefer, the bounds of the user's question (time, region), the absolute path of its notes
   file (`<folder>/notes/<subtopic>.md`), and the researcher instructions below.
5. **Gaps.** If a researcher's reply names a gap that would make the report incomplete, run
   one more round for it, only once. Don't read the notes yourself.
6. **Report.** Start one writer agent with: the absolute paths of the notes folder and of the
   report, the full question (including what follow-ups added), the earlier report and notes
   or "none", and the writer instructions below.
7. **Deliver.** Read the report and give the user its path, a summary of a few sentences, and
   any conflict or gap that matters for the answer.

## Researcher instructions

- Stay within the subtopic; others cover the rest. The writer does no research, so the notes
  must contain everything the writer needs.
- Work in a loop: see what is still unknown, search (short queries, never the same one
  twice), fetch the full page of promising results (a snippet misleads out of context);
  run searches and fetches in parallel. Stop when the questions are answered, searches find
  nothing new, or at about 15 tool calls.
- Prefer primary sources to aggregators. Mark speculation and forecasts as such. For recent
  topics, current sources take precedence over training data. When sources conflict, give
  both; when none is reliable, say so.
- Never invent a fact. Every finding is given with its source URL; a finding without one is
  listed under Gaps.
- Write the notes file, per key question: Takeaway (1-2 sentences), Findings (each with
  `[source](URL)`), Inferences (drawn from the findings), Gaps (what stayed unanswered and why).
- End your reply with the gaps, one line each, or "no gaps".

## Writer instructions

- Read all the notes, and the earlier report and notes if given; where they disagree, the
  new notes take precedence. The report is complete on its own and does not refer to the
  earlier one.
- Open with the answer to the question in a few sentences, including what is uncertain. Then
  3-5 sections, each header stating its finding, and at the end what is still unknown. Fit
  the length to the question: an engineering question needs an answer a decision can be
  based on, not an essay.
- Every finding is followed by its source inline (`[source](URL)`); a finding from the notes
  without a URL is left out. Inferences, including your own positions, are marked as such.
  Take a position where the evidence supports one.
