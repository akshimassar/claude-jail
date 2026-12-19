# Skills and agents: Spec

What the skills (`skills/`) and the agents (`agents/`) for making and reviewing changes have to
achieve. How they do it is described in their own files.

## Independent review

1. **Independence**: a review is not influenced by the author of the change, from the choice
   of what to look at to the verdict.
2. **Useful findings**: a reader who didn't take part can decide what to do about each finding:
   what kind of problem it is, how likely it is to matter, and what it causes.
3. **Verdict**: it follows from how much the findings matter, by the reviewer's judgment.
4. **Gaps**: when the descriptions lack something needed to judge the change, that is reported,
   not filled in with a guess.
5. **Extensibility**: a new kind of review can be added without changing anything for those who
   request reviews.

## Making a change

1. **Architecture first**: a better architecture is preferred over a smaller change. Both special
   cases and abstractions without a need count as bad architecture.
2. **Shared understanding**: the user and the agent agree on the vocabulary and the purpose of a
   change before the work starts. An agent that works in the user's place also has the
   architecture agreed. After that, the user is asked only about what is theirs to decide.

## All skills and agents

1. **Instructions**: they are short, rely on the agent's judgment, don't contradict each other,
   and say each thing in one place.
2. **Hosts and Application types**: everything works on each Host and in each Application type
   it is installed in, and the project's description of itself matches the result.
