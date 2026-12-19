---
name: layered-architecture
description: How a system is separated into Layers, what makes the separation good, its Violations and the questions to judge it by. Use when designing or changing something that spans more than one module, component, process or protocol level, when reviewing such a change, when writing architecture documentation, or when working out how an existing program is built.
---

# Layered architecture

Capitalized words are the terms this skill defines; used so, they mean only that.

## The model

1. A **Layer** is one level of abstraction, with its own concepts and terms. Its
   **Actors** (modules, classes, processes, services, people) work with those concepts
   only.
2. A Layer offers its services to the Layer above through its **Interface**: an API, a
   protocol, a module's public functions. It uses the Layer below only through that
   Layer's Interface.
3. A **Dependency** is one part using another: a call, an import, a shared file or format,
   a protocol message. The Dependencies of a good structure are on the next Layer down,
   through its Interface.
4. Layers exist at every scale: modules in code; processes, services and protocol stacks
   in a system (TCP, TLS, HTTP, the application); the path of a request from the user's
   intent through an agent and a tool to the OS.

## What makes the separation good

1. **One level of abstraction per Layer.** The Interface is stated in the Layer's own
   terms; it exposes no details of the Layers below.
2. **Dependencies point down.** A Layer has no Dependency on its users. When it has to
   call a Layer above, it does so through an Interface it defines itself (a callback, an
   event).
3. **Substitution.** Another implementation of a Layer's Interface could replace it
   without changes above it.
4. **Change locality.** A likely change in requirements needs changes in one Layer only.
   Decisions that are likely to change are hidden inside one Layer.
5. **An abstraction is justified** when it hides a decision likely to change, or has
   more than one user. Otherwise it is a pass-through: leave it out. A Layer that only
   forwards calls is to be removed; a Layer that works on two levels is to be split in two.
   Prefer a small standard set (e.g. not found, conflict, invalid) mapped once at a
   boundary over a type per case; a type per case is justified only when its users
   handle the cases differently.

Example (invented): the main logic checks HTTP status codes. Once it also runs over other
transports, it has to check each one's result as well: the HTTP status code, a command's
exit code, the queue's delivery status, and each new transport adds a branch to it. Mapped
once in each transport's own Layer, the main logic checks one result: "not found". While
HTTP stays its only transport and the logic is thin, the mapping Layer would be a
pass-through, and checking the status code in place is acceptable.

## Violations

1. **Skipping a Layer**: a Dependency on a Layer two or more levels down.
2. **Reaching into internals**: a Dependency on a Layer's private state, files or
   functions instead of its Interface.
3. **Upward Dependency**, and Dependency cycles.
4. **Leaky abstraction**: an Interface exposes the details of a Layer below.
5. **Mixed levels**: one Actor works on two levels of abstraction.
6. **Special casing**: a case the general mechanism doesn't cover is handled by an exception
   added to it or around it, instead of by changing the mechanism so that it covers the case
   too. The mechanism alone then no longer explains the behaviour: one has to know the
   exceptions as well.
7. **Duplicated knowledge**: the same decision or format is written in several places, so
   changing it means changing all of them. Similar code is not a duplicate if the versions
   may intentionally diverge.
8. **Symptom patched**: a fix in a higher Layer for a cause that arises in a lower one.
9. **Compensating change**: a change that needs another change in an unrelated place.
10. **Unneeded part**: a Layer whose abstraction is not justified (item 5 of "What makes the
    separation good"), or a feature, option or parameter that nothing needs yet:
    over-engineering, premature generalization.
11. **Surprising semantics**: an Interface behaves differently from what its name and the
    domain suggest.

## Questions to judge a structure

1. What are the Layers, named in the domain's terms, and which Layer does each part belong
   to?
2. Is each Dependency on the next Layer down, through its Interface?
3. Can each Interface be described without terms of other Layers?
4. If a Layer were replaced, what above it would have to change?
5. Would a likely change in requirements need changes in one Layer only?
6. Does any Layer only forward calls? Does any Actor work on two levels?
7. Where does the problem arise, and is it fixed in that Layer?
8. Is there a Layer, feature, option or parameter that nothing needs yet?
9. Is any decision or format written in more than one place?

## When there is no clean option

1. When existing code already has a Violation, point it out and suggest the fix instead of
   following the pattern.
2. When a trade-off makes a Violation unavoidable (performance, an Interface that can't be
   changed, such as a library's), present it to the user with what it costs.

## Presentation

1. In a response: a numbered list of the Layers from top to bottom, each with its Actors
   and Interface; then the Dependencies between them, each Violation marked.
2. In a document: the same list, plus a PlantUML diagram.
