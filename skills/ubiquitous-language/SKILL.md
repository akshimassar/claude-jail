---
name: ubiquitous-language
description: The shared vocabulary of a project - its Violations, and the file the agreed Terms are recorded in. Use when a project calls one concept by several names or one name means several things, when a concept the work needs has no term, when naming new interfaces, modules, types, actions or states, and when writing documentation.
---

# Ubiquitous language

Capitalized words are the terms this skill defines, or the skill `layered-architecture`
does; used so, they mean only that.

## The model

1. The **Ubiquitous Language** of a project is its shared vocabulary, used the same way in
   conversation, in documentation and in code (Domain-Driven Design).
2. A **Term** names a **Concept**: a thing, a process, an action, a state, a role or an
   event.
3. Each Term has a **Scope**: a Layer, and within a Layer possibly a **Bounded Context**, an
   area split off by subject rather than by level. Within its Scope, a Term means one thing.
   Example (invented): in an online shop, an order is what the customer bought in the sales
   context, and a picking job in the warehouse context; both are on the same Layer.

## Violations

1. **Synonyms**: several Terms for one Concept.
2. **Homonyms**: one Term for several Concepts within a Scope, or across Scopes without a
   qualifier. Where the same word exists in several Scopes, it is qualified by its Scope: a
   TLS session, an HTTP session, a login session.
3. **Missing Term**: a Concept the work refers to only by description.
4. **Ad hoc Term**: a Term of the project's own where the domain has an established one.
5. **Implementation name**: a Term that names the mechanism instead of the Concept's
   meaning in the domain. Example (invented): *freeze* names the action; *SIGSTOP the jail*
   names how it is done, and becomes wrong once the mechanism changes.
6. **Divergence**: code, documentation and conversation use different Terms for one Concept.

To judge a vocabulary, list the Concepts with each one's Term and Scope, and check them
against these.

## The vocabulary file

1. The project's agreed Terms are in `TERMS.md` at its root, unless the user names another
   place. Read it when this skill applies, unless it is already in context (imported from
   the project's `CLAUDE.md` or `AGENTS.md`).
2. Record a Term only for a Concept the project actually uses; don't invent Terms to have
   everything named.
3. A new or changed Term is proposed to the user and recorded only once the user agrees.
4. The file has a section per Layer, and in it a section per Bounded Context when the Layer
   has several. Each lists its Terms in two groups: Things (things, roles, states) and
   Actions (actions, processes). An event is recorded in the entry of the action it
   results from.
5. An entry is the Term and a one-line definition, with a list of the words to avoid for
   it (synonyms in use, old names) when there are any. Terms are capitalized and in bold,
   in their own entries and wherever a definition mentions them.

Example (invented):

```markdown
# Terms

## Business layer

### Warehouse context

Things:
- **Order**: a picking job for one package.
  - Avoid: job, task, shipment

Actions:
- **Pick** an **Order**: collect its items from the shelves. Results in *Order picked*,
  which starts the packing.
```
