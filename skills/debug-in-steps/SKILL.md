---
name: debug-in-steps
description: Debug in steps (Facts, Model, Plan), stopping after each for the user.
disable-model-invocation: true
---

# Debug in steps

The steps exist so the user and Claude build a shared picture of the problem at the user's
pace, not to reach a fix faster. The user decides what to do once they understand what is
happening.

Present one step per response, then stop. No preview of the next step, no fix, no "next I
would...". Keep each step short enough to read in one go. The user's reply is input, not only
a go-ahead: corrections to the facts or the model change what comes next. When the user asks
for a specific check within a step, do that check and report it; don't skip ahead.

1. **Facts**: what is happening. Observations (outputs, logs, state, reproductions), each with
   where it came from. Keep what was observed apart from what is assumed, and say what is not
   known yet.
2. **Model**: an explanation of what is happening. List every stage and factor between the
   cause and the symptom (inputs, configuration, components, timing, environment), how they
   connect, and for each one whether it is verified or assumed. Say which facts support the
   model and which contradict it; offer competing models when the facts don't decide.
3. **Plan**: confirming checks (what each would prove or disprove in the model) or corrective
   changes (what each would change and why). The user picks; then run only what they picked.

After a check or a change, go back to Facts with the new observations.
