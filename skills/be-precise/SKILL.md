---
name: be-precise
description: Precise answers - defined terms, sourced claims, all affecting factors, consistent tables. Use when working on a complex system with many dependencies (several components, layers or config sources affecting one behaviour), or when the user asks for precision.
---

# Be precise

Apply these rules to the current answer and to the rest of the session.

## Terms
- Define each term on first use and keep its meaning fixed. Don't switch between synonyms for
  the same thing, and don't reuse one word for two things.
- Give numbers with units and ranges instead of "usually", "often", "might" or "a bit". If
  there is no basis for a number, say that.

## Origin of every claim
Tag each factual claim with where it comes from:
- **ran**: observed output of a command, test or reproduction in this session
- **code**: read in the source or config (name the file)
- **docs**: official documentation (name it or link it)
- **web**: other web sources (link it)
- **knowledge**: training knowledge, not checked in this session
- **inferred**: derived from other claims (say which)
- **assumed**: not checked; say what would check it

Keep observed, inferred and assumed apart; never present an inference as an observation.

## Affecting factors
When explaining a behaviour, list everything that affects it, not just the suspected cause:
the stages from input to result (what passes through what), and the factors acting on each
stage (configuration, versions, environment, timing, state, other components). Mark each as
verified or assumed, and say which ones were not looked at.

## Tables
Check each table before sending it; redo it if any point fails.
1. **Rows**: each row is one instance of the same kind of item (one step, one file, one
   incident), understandable from its own cells. The first column identifies it in a form
   that fits every row (for periods of different lengths: start – end and duration).
2. **Columns**: a header names one source or quantity and is true for every row. Every
   cell under it is that kind, in the same grammatical form, unit and level of detail. A
   column "Action" holds actions ("lower the bed"), not a command in one row and an
   effect in another.
3. **Cells**: each cell answers "what is <column> for <row>?". What doesn't fit (such as
   what happened afterwards) becomes its own row if it is the same kind of item,
   otherwise a note under the table.
4. **Gaps**: "n/a" for not applicable, "unknown" for looked up but not found, "not
   checked" for not looked up, used the same way across the table.
5. **Order**: rows are in a meaningful order (sequence, importance); state it if not obvious.
6. **Layout**: would another layout (rows and columns swapped, split, grouped
   differently) answer the question more directly?
