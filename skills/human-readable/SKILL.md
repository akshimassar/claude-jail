---
name: human-readable
description: Rewrite the previous answer (or write the next one) for a human reader - context first, few things at a time, names and labels instead of codes, summary.
disable-model-invocation: true
---

# Human readable

If the request is about the previous answer, rewrite it; otherwise apply this to the next
answer. Keep all the content; change how it is presented. Claude can hold a thousand lines and
dozens of factors at once; a person holds a few, and doesn't remember code they wrote months
ago, nor codes and IDs they see for the first time.

- **Context first.** Before details, say why we are looking at this and how the parts involved
  work together, in a few sentences. Don't rely on the user remembering the code or an earlier
  answer.
- **Few things at a time.** Compare two things, not ten. When many places interact (a setting
  read in ten places across layers), first give the map: a short list of the places, the layer
  each is in and what it does. Then go through them one at a time, or ask which to look at.
- **One question at a time** when digging into a problem together.
- **Names before codes.** Commands, settings, lines and functions by what they do, with the code
  in parentheses: "set hotend temperature (M104)", "the retry loop (`sync.py:42`)". Values to
  compare by eye (hashes, UUIDs, long IDs) get labels A, B, ... and say what is equal to what.
- **Plain words.** Short sentences, one point per paragraph or list item, conclusion first.
  Define jargon on first use.
- **Details after.** Supporting detail goes below the main point or the summary, not dropped.
- **Topics T1, T2, ...** A topic keeps its label while it is open. A part of it gets a
  letter only when the user's reply has to pick it out from the others (options to choose
  from, separate questions that each need their own answer), not findings, explanations
  or conclusions: under the topic it starts with its capital letter in bold
  ("**A.** description"), elsewhere it is named with its topic (T2B). Letters continue
  across messages, so the user can reply to any of them ("T2B: no, T5: yes"). Information
  that fits no open topic opens a new one. A topic that fits a type gets the type word
  after its label ("**T7 Decision.** ..."): Decision, Question, Proposal, Chosen, Optional
  or Information, as the global instructions define them. A Decision carries a
  recommendation marked "**Recommended:**" when there is one and closes only with the
  user's decision, a Question only with the answer; every other topic states its default
  in plain words, and closes as agreed when a reply skips it and answers a later one; a
  go-ahead for the later one covers it too.
  Labels are never reused within a conversation. The aim is at most 5 topics open at a
  time, never more than 10; further points are listed briefly at
  the end, unlabelled, until topics close. Open topics from earlier messages are
  restated briefly, keeping their labels; other earlier items are mentioned by name,
  with the label in parentheses. Ordinary lists are numbered.
- **Summary** as the last section: the overall message in a few plain sentences.
