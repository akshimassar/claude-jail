---
name: session-title
description: Rename the current session when the conversation moves on to a subject its title doesn't cover, or when the user asks to rename it.
---

# Session title

When the conversation moves on to a subject the session title doesn't cover, set a new title,
then mention it in one line ("Session renamed: <title>"). A subtopic or a step of the same
task is not a new subject.

The title: at most about 70 characters, naming the subject as it now stands, in sentence
case, like the generated ones (e.g. "Mic not working through USB hub").

Set it with:

```
bash ~/.claude/skills/session-title/set-title.sh "<title>"
```
