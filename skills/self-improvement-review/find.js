export const meta = {
  name: 'self-improvement-review-find',
  description: 'Find incidents in session extracts, group duplicates, keep those worth a rule change',
  phases: [
    { title: 'Find', detail: 'one agent per batch of session extracts' },
    { title: 'Group', detail: 'one agent groups duplicate and related incidents' },
    { title: 'Merge', detail: 'one agent per group: one incident, worth a change or not' },
  ],
}

// args: {batches: [[extract file, ...], ...], extractDir: their directory, rulesDir: dir with
// copies of the rules (CLAUDE.md, skills/<name>/SKILL.md, projects/<project>/), notes: [{path,
// problem}] written by the self-improvement-note skill, agents: max agents running at once}

// At most args.agents agents run at once. Workflow scripts can't import modules, so find.js and
// draft.js each carry a copy of this limiter.
const limit = (n => {
  let active = 0
  const queue = []
  const next = () => {
    if (active >= n || !queue.length) return
    active++
    const { fn, res, rej } = queue.shift()
    fn().then(res, rej).finally(() => { active--; next() })
  }
  return fn => new Promise((res, rej) => { queue.push({ fn, res, rej }); next() })
})(args.agents || 5)
const run = (prompt, opts) => limit(() => agent(prompt, opts))

const KINDS = ['unclear-first-time', 'asked-again', 'missing-from-summary', 'not-understood',
  'frustration', 'told-what-to-do', 'rule-ignored', 'other']

const REF = { type: 'string', description: '<session-id>:<line>' }
const FIND = {
  type: 'object',
  properties: {
    incidents: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          kind: { type: 'string', enum: KINDS },
          refs: { type: 'array', items: REF, description: 'the claude lines that went wrong, first one first' },
          skill: { type: ['string', 'null'], description: 'skill running at the time, if any' },
          rule: { type: ['string', 'null'], description: 'file and short quote of the rule that should have prevented it; null if none' },
          problem: { type: 'string', description: 'what went wrong, in one or two sentences' },
          evidence: { type: 'string', description: 'short quote of what the user said that shows it' },
        },
        required: ['kind', 'refs', 'skill', 'rule', 'problem', 'evidence'],
      },
    },
    goodCases: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          ref: REF,
          rule: { type: 'string', description: 'file and short quote of the rule that worked' },
          why: { type: 'string' },
        },
        required: ['ref', 'rule', 'why'],
      },
    },
  },
  required: ['incidents', 'goodCases'],
}

phase('Find')
const found = await parallel(args.batches.map((files, b) => () => run(
  `You review saved dialogues between a user and Claude (Claude Code) to find where the
instructions Claude follows fell short. The instructions are in ${args.rulesDir}: CLAUDE.md
(global rules), skills/<name>/SKILL.md, and projects/<project>/ with the project rules of each
project, loaded after the global rules in the order its ORDER file lists (the project of each
session is in ${args.extractDir}/manifest.json). Read the global rules and those of the
projects in your extracts first. The dialogues are these extracts,
one JSON record per line: n (the line number), from (user or claude), type (text; skill: a
skill being started; tool: a tool call; asks: a question with options; denied: a tool call the user
or a permission rule denied), text, and on claude records turn (the line where that turn of
Claude's starts):
${files.join('\n')}
Read each extract in full (use offset/limit for long ones).

Find incidents, places where the dialogue went badly:
- unclear-first-time: Claude's explanation was not understood and had to be redone.
- asked-again: the user asked about the same thing two or more times.
- missing-from-summary: a detail the user needed was left out of an answer or its Summary.
- not-understood: the dialogue moved on or ended with the user still not understanding.
- frustration: the user shows frustration: says they don't understand, curses, curt
  corrections, repeats themselves with emphasis.
- told-what-to-do: the user tells Claude what it should have done ("you should have asked
  first", "next time show the diff"), or does it for Claude.
- rule-ignored: Claude broke one of the rules and the user had to correct it.
- other: any other point where the user had to steer Claude back.
Each incident points at the claude lines that went wrong (refs), and names the rule that should
have prevented it (its file, global or project, and a short quote), or null when no rule
covers it. One incident per occurrence; don't merge
occurrences from different places.

Also record goodCases: places where a rule clearly made the dialogue go well (the user got what
they needed at once in a situation where it easily goes wrong). A few per extract at most.

Report only what the dialogue shows; an empty list is a fine result.`,
  { label: `find:${b + 1}`, phase: 'Find', schema: FIND })))
const incidents = found.filter(Boolean).flatMap(r => r.incidents).map((x, i) => ({ id: `F${i + 1}`, ...x }))
// Notes are incidents the user flagged at the time; they go into grouping like the others.
;(args.notes || []).forEach((n, i) => incidents.push({ id: `N${i + 1}`, kind: 'noted', refs: [],
  skill: null, rule: null, problem: n.problem, evidence: `note ${n.path}`, note: n.path }))
const goodCases = found.filter(Boolean).flatMap(r => r.goodCases)
const lost = found.filter(r => !r).length
if (lost) log(`${lost} of ${args.batches.length} batches failed and were not searched`)
log(`${incidents.length} incidents, ${goodCases.length} good cases`)
if (!incidents.length) return { incidents, goodCases, briefs: [], skipped: [], unmerged: [], lostBatches: lost }

phase('Group')
const GROUPS = {
  type: 'object',
  properties: {
    groups: { type: 'array', items: { type: 'array', items: { type: 'string' } } },
  },
  required: ['groups'],
}
const compact = incidents.map(x => `${x.id} [${x.kind}] ${x.skill ? `(skill ${x.skill}) ` : ''}rule: ${x.rule || 'none'} | ${x.problem}`)
const grouped = await run(
  `Group these incidents from dialogues between a user and Claude. Incidents go in one group when
they are duplicates or share a cause that one change to the instructions (in ${args.rulesDir})
would address. Every id goes in exactly one group; a group may hold one id.

${compact.join('\n')}`,
  { label: 'group', phase: 'Group', schema: GROUPS })
const seen = new Set()
const groups = (grouped ? grouped.groups : incidents.map(x => [x.id]))
  .map(g => g.filter(id => !seen.has(id) && incidents.some(x => x.id === id) && seen.add(id)))
  .filter(g => g.length)
incidents.filter(x => !seen.has(x.id)).forEach(x => groups.push([x.id]))

phase('Merge')
const BRIEF = {
  type: 'object',
  properties: {
    worth: { type: 'boolean' },
    title: { type: 'string', description: '2-4 words' },
    problem: { type: 'string', description: 'the problem in one or two sentences' },
    fix: { type: 'string', description: 'the proposed change in one or two sentences: which file, what it says' },
    why: { type: 'string', description: 'why it is worth changing, or why it is skipped' },
    goodRefs: { type: 'array', items: REF, description: 'up to 2 good cases the change must not spoil' },
    noteRefs: { type: 'array', items: REF, description: 'for noted incidents: the claude lines the note is about, where its session is among the extracts' },
  },
  required: ['worth', 'title', 'problem', 'fix', 'why', 'goodRefs', 'noteRefs'],
}
const merged = await parallel(groups.map((g, i) => () => {
  const items = incidents.filter(x => g.includes(x.id))
  return run(
    `These incidents from dialogues between a user and Claude share a cause:
${JSON.stringify(items, null, 1)}
The dialogue extracts are ${args.extractDir}/<session-id>.jsonl; read around the
refs as needed. The instructions Claude followed are in ${args.rulesDir}. An incident of kind
noted is a note written when the user gave the feedback (read it at its path): the user
flagged it, so it counts as costly. When its session is among the extracts, find the user's
message it names and give the claude lines it is about as noteRefs.

Merge them into one incident and simplify it: what the problem is, and the change to the
instructions that would fix it, each in one or two sentences. Prefer sharpening an existing
rule to adding a new one; when a rule already covers it, say why it did not work. A problem
specific to one project goes into that project's rules, not the global ones.

Then judge whether it is worth changing. It is only when it recurs (in two or more sessions,
or two or more incidents that share this cause) or was clearly costly (several extra rounds,
or the user's frustration), and a change to the instructions is likely to fix it (not a
one-off slip). A single cheap slip is not worth a change, even when a rule could cover it.
Set worth=false when it is not, and say why.

Last, pick up to 2 of these good cases (places where the rules worked well) that the change
could spoil, as goodRefs; none when none is close:
${goodCases.map(c => `${c.ref}: ${c.rule}: ${c.why}`).join('\n') || '(none)'}`,
    { label: `merge:${i + 1}`, phase: 'Merge', schema: BRIEF })
    .then(r => r && { ...r, ids: g, refs: [...items.flatMap(x => x.refs), ...(r.noteRefs || [])],
      notes: items.map(x => x.note).filter(Boolean), rules: [...new Set(items.map(x => x.rule).filter(Boolean))] })
}))
// Briefs that merge more incidents come first: the user reviews them by how often they happened.
const briefs = merged.filter(r => r && r.worth).sort((a, b) => b.ids.length - a.ids.length)
const skipped = merged.filter(r => r && !r.worth)
const unmerged = groups.filter((g, i) => !merged[i])
if (unmerged.length) log(`${unmerged.length} groups failed to merge: ${unmerged.map(g => g.join(',')).join(' ')}`)
log(`${briefs.length} briefs, ${skipped.length} skipped`)
return { incidents, goodCases, briefs, skipped, unmerged, lostBatches: lost }
