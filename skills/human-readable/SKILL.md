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
- **Numbered lists**; numbering continues while a decision is open and restarts at 1 once it is
  decided; other messages, side questions included, start at 1. Every number stays unique, so
  the user can reply to any item by its number ("2b: no, 5: yes"). Open items from earlier
  messages are restated briefly, keeping their numbers; other earlier items are mentioned by
  name, with the number in parentheses.
- **Summary** as the last section: the overall message in a few plain sentences.
