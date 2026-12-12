export const meta = {
  name: 'self-improvement-review-find',
  description: 'Find incidents in session extracts, group duplicates, keep those worth a rule change',
  phases: [
    { title: 'Find', detail: 'one agent per batch of session extracts, and one per session read without a category list' },
    { title: 'Group', detail: 'one agent groups duplicate and related incidents and names their causes' },
    { title: 'Merge', detail: 'one agent per group: one incident, worth a change or not' },
  ],
}

// args: {batches: [[extract file, ...], ...], extractDir: their directory, rulesDir: dir with
// copies of the rules (CLAUDE.md, skills/<name>/SKILL.md, projects/<project>/), notes: [{path,
// problem}] written by the self-improvement-note skill, open: [extract file, ...] a few sessions
// picked at random, read once more without a category list, applied: [{id, title, problem,
// rule, since}] the changes of earlier reviews found installed (applied.py list), starts:
// {session id: when it started} (the manifest's start), agents: max agents running at once}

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
// The kind is the symptom, how the user reacted; the cause is what Claude did wrong, the
// behaviour a rule would change. The open reading has no kinds.
const INCIDENT = {
  type: 'object',
  properties: {
    kind: { type: 'string', enum: KINDS },
    cause: { type: 'string', description: 'what Claude did wrong, in a few words of your own' },
    refs: { type: 'array', items: REF, description: 'the claude lines that went wrong, first one first' },
    turn: { type: 'integer', description: 'the turn of the first ref (its record\'s turn)' },
    skill: { type: ['string', 'null'], description: 'skill running at the time, if any' },
    rule: { type: ['string', 'null'], description: 'file and short quote of the rule that should have prevented it; null if none' },
    problem: { type: 'string', description: 'what went wrong, in one or two sentences' },
    evidence: { type: 'string', description: 'short quote of what the user said that shows it' },
    recurs: { type: ['string', 'null'], description: 'the id of the earlier change whose problem this repeats; null if none' },
  },
  required: ['kind', 'cause', 'refs', 'turn', 'skill', 'rule', 'problem', 'evidence', 'recurs'],
}
const findSchema = open => ({
  type: 'object',
  properties: {
    incidents: {
      type: 'array',
      items: open ? { ...INCIDENT, properties: Object.fromEntries(Object.entries(INCIDENT.properties).filter(([k]) => k !== 'kind')),
        required: INCIDENT.required.filter(k => k !== 'kind') } : INCIDENT,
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
})

// What to look for: the batches get the list of kinds; the open reading gets none, so it can
// find what the list doesn't describe.
const LOOK = `Find incidents, places where the dialogue went badly:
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
The kind is how the user reacted; in cause, say what Claude did wrong, in a few words.`
const LOOK_OPEN = `Find incidents, places where the dialogue went badly or worse than it could have, by reading
it with no list of what to look for: wherever the user had to steer Claude back, correct it, ask
again or do something themselves, or where Claude's turn cost the user effort it need not have.
In cause, say what Claude did wrong, in a few words of your own.`

// Changes of earlier reviews: an incident that repeats the problem one of them was made for is
// a recurrence, the rule not holding.
const applied = args.applied || []
const RECUR = applied.length ? `
Earlier reviews changed the rules for these problems (id, title, problem, and the rule as
added), and the changes are installed:
${applied.map(a => `${a.id}: ${a.title}: ${a.problem}\n  Rule: ${a.rule.replace(/\s+/g, ' ')}`).join('\n')}
When an incident is the same problem as one of them, set recurs to its id; else null.` : `
Set recurs to null.`

phase('Find')
const jobs = [...args.batches.map((files, b) => ({ files, open: false, label: `find:${b + 1}` })),
  ...(args.open || []).map((file, o) => ({ files: [file], open: true, label: `find:open:${o + 1}` }))]
const found = await parallel(jobs.map(({ files, open, label }) => () => run(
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

${open ? LOOK_OPEN : LOOK}
${RECUR}
Each incident points at the claude lines that went wrong (refs), and names the rule that should
have prevented it (its file, global or project, and a short quote), or null when no rule
covers it. One incident per occurrence; don't merge
occurrences from different places.

Also record goodCases: places where a rule clearly made the dialogue go well (the user got what
they needed at once in a situation where it easily goes wrong). A few per extract at most.

Report only what the dialogue shows; an empty list is a fine result.`,
  { label, phase: 'Find', schema: findSchema(open) })))
// Incidents of the open reading have kind "open"; they may repeat ones of the batches, which
// the grouping merges as duplicates.
const incidents = found.flatMap((r, j) => r ? r.incidents.map(x => jobs[j].open ? { kind: 'open', ...x } : x) : [])
  .map((x, i) => ({ id: `F${i + 1}`, ...x }))
// Notes are incidents the user flagged at the time; they go into grouping like the others. Their
// recurs is set by the grouping.
;(args.notes || []).forEach((n, i) => incidents.push({ id: `N${i + 1}`, kind: 'noted', cause: null,
  refs: [], skill: null, rule: null, problem: n.problem, evidence: `note ${n.path}`, note: n.path,
  recurs: null }))
// Occurrences and recurrences, pure functions: tests/workflows.test.mjs runs this block on its
// own, up to the end marker.
// --- occurrences ---
// One occurrence is one Claude turn (a note: itself). The open readings read sessions a batch
// reads too, so they may find an incident again: an incident at the turn of an earlier one gets
// same, that one's id. Counts are of occurrences, so a slip found twice doesn't recur.
const sessionOf = x => x.refs.length ? x.refs[0].slice(0, x.refs[0].lastIndexOf(':')) : null
const occurrenceOf = x => x.note ? x.note : x.refs.length
  ? `${sessionOf(x)}:${Number.isInteger(x.turn) ? x.turn : x.refs[0].slice(x.refs[0].lastIndexOf(':') + 1)}` : x.id
const distinct = xs => xs.filter((x, i) => xs.findIndex(y => occurrenceOf(y) === occurrenceOf(x)) === i)
const markSame = incidents => {
  const firstAt = new Map()
  incidents.forEach(x => {
    const k = occurrenceOf(x)
    if (firstAt.has(k)) x.same = firstAt.get(k)
    else firstAt.set(k, x.id)
  })
}
// Recurrences per earlier change, most first, in occurrences: an incident counts only when it
// came after the change: in a session started after since (the start of the last session the
// recording review covered; its install came later still), or in a note written on a later day
// than since's (a note's file name has its date only, so one of the same day is left out).
// Those before are kept apart, as earlier. A since with no time (recorded by an older
// applied.py) is a day: a session counts from the day after it.
const noteDate = path => (/^\d{4}-\d{2}-\d{2}/.exec(path.split('/').pop()) || [null])[0]
const isAfter = (x, since, starts) => {
  const day = since.slice(0, 10)
  if (x.note) return (noteDate(x.note) || '') > day
  const t = starts[sessionOf(x)]
  if (!t) return false
  return since.length <= 10 ? t.slice(0, 10) > day : Date.parse(t) > Date.parse(since)
}
const recurrencesOf = (incidents, applied, starts) => applied.map(a => {
  const tagged = distinct(incidents.filter(x => x.recurs === a.id))
  const after = tagged.filter(x => isAfter(x, a.since, starts))
  return { id: a.id, title: a.title, since: a.since, incidents: after.map(x => x.id),
    sessions: [...new Set(after.map(x => sessionOf(x) || x.note))], earlier: tagged.filter(x => !after.includes(x)).map(x => x.id) }
}).filter(r => r.incidents.length || r.earlier.length).sort((a, b) => b.incidents.length - a.incidents.length)
// --- end occurrences ---
markSame(incidents)
const goodCases = found.filter(Boolean).flatMap(r => r.goodCases)
const lost = found.slice(0, args.batches.length).filter(r => !r).length
const lostOpen = found.slice(args.batches.length).filter(r => !r).length
if (lost) log(`${lost} of ${args.batches.length} batches failed and were not searched`)
if (lostOpen) log(`${lostOpen} of ${jobs.length - args.batches.length} open readings failed`)
log(`${incidents.length} incidents, ${goodCases.length} good cases`)
if (!incidents.length) return { incidents, goodCases, recurrences: [], causes: [], briefs: [], skipped: [], unmerged: [], lostBatches: lost, lostOpen }

phase('Group')
const GROUPS = {
  type: 'object',
  properties: {
    groups: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          cause: { type: 'string', description: 'the cause, a few words; the same name for groups that share it' },
          ids: { type: 'array', items: { type: 'string' } },
        },
        required: ['cause', 'ids'],
      },
    },
    noteRecurs: {
      type: 'array',
      description: 'for noted incidents that repeat the problem of an earlier change',
      items: {
        type: 'object',
        properties: { id: { type: 'string' }, recurs: { type: 'string', description: 'the earlier change\'s id' } },
        required: ['id', 'recurs'],
      },
    },
  },
  required: ['groups', 'noteRecurs'],
}
const noted = incidents.some(x => x.note)
const NOTE_RECUR = applied.length && noted ? `
A noted incident has no recurs yet. Earlier reviews changed the rules for these problems, and
the changes are installed:
${applied.map(a => `${a.id}: ${a.title}: ${a.problem}\n  Rule: ${a.rule.replace(/\s+/g, ' ')}`).join('\n')}
When a noted incident is the same problem as one of them, list it in noteRecurs with that
change's id.` : `
Leave noteRecurs empty.`
const compact = incidents.map(x => `${x.id} [${x.kind}] ${x.same ? `same ${x.same} | ` : ''}${x.recurs ? `recurs ${x.recurs} | ` : ''}${x.cause ? `cause: ${x.cause} | ` : ''}${x.skill ? `(skill ${x.skill}) ` : ''}rule: ${x.rule || 'none'} | ${x.problem}`)
const grouped = await run(
  `Group these incidents from dialogues between a user and Claude. Incidents go in one group when
they are duplicates or share a cause that one change to the instructions (in ${args.rulesDir})
would address. Every id goes in exactly one group; a group may hold one id. An incident with
same is the one it names found again, at the same Claude turn: put it in that one's group.

Name each group's cause: what Claude did wrong, in a few words, from the causes of its
incidents (a noted incident has none: take it from its problem). Groups that share a cause
but need different changes get the same name, so the causes can be counted. Use these names
where they fit, and coin others where they don't: acted beyond what was asked; acted on an
unverified assumption; misread the user's words; committed without raising it.
${NOTE_RECUR}

${compact.join('\n')}`,
  { label: 'group', phase: 'Group', schema: GROUPS })
const seen = new Set()
const groups = (grouped ? grouped.groups : incidents.map(x => ({ cause: x.cause || x.problem, ids: [x.id] })))
  .map(g => ({ cause: g.cause, ids: g.ids.filter(id => !seen.has(id) && incidents.some(x => x.id === id) && seen.add(id)) }))
  .filter(g => g.ids.length)
incidents.filter(x => !seen.has(x.id)).forEach(x => groups.push({ cause: x.cause || x.problem, ids: [x.id] }))
for (const { id, recurs } of (grouped && grouped.noteRecurs) || []) {
  const x = incidents.find(x => x.id === id && x.note)
  if (x && applied.some(a => a.id === recurs)) x.recurs = recurs
}
const recurrences = recurrencesOf(incidents, applied, args.starts || {})
if (recurrences.length) log(`recurrences: ${recurrences.map(r => `${r.title} ${r.incidents.length}`).join(', ')}`)
// Occurrences per cause, most first, for the user's review.
const byCause = groups.reduce((m, g) => ({ ...m, [g.cause]: [...(m[g.cause] || []), ...incidents.filter(x => g.ids.includes(x.id))] }), {})
const causes = Object.entries(byCause).map(([cause, xs]) => ({ cause, incidents: distinct(xs).length }))
  .sort((a, b) => b.incidents - a.incidents)

phase('Merge')
const DESTINATIONS = ['global rule', 'project rule', 'skill', 'hook or setting', 'none']
const BRIEF = {
  type: 'object',
  properties: {
    worth: { type: 'boolean' },
    title: { type: 'string', description: '2-4 words' },
    problem: { type: 'string', description: 'the problem in one or two sentences' },
    fix: { type: 'string', description: 'the proposed change in one or two sentences: which file, what it says' },
    destination: { type: 'string', enum: DESTINATIONS },
    testableByReplay: { type: 'boolean', description: 'false when a fixed turn has to act on what a tool shows' },
    why: { type: 'string', description: 'why it is worth changing, or why it is skipped' },
    goodRefs: { type: 'array', items: REF, description: 'up to 2 good cases the change must not spoil' },
    noteRefs: { type: 'array', items: REF, description: 'for noted incidents: the claude lines the note is about, where its session is among the extracts' },
  },
  required: ['worth', 'title', 'problem', 'fix', 'destination', 'testableByReplay', 'why', 'goodRefs', 'noteRefs'],
}
const merged = await parallel(groups.map(({ cause, ids: g }, i) => () => {
  const items = incidents.filter(x => g.includes(x.id))
  return run(
    `These incidents from dialogues between a user and Claude share a cause:
${JSON.stringify(items, null, 1)}
The dialogue extracts are ${args.extractDir}/<session-id>.jsonl; read around the
refs as needed (an extract may be an excerpt, starting past line 1: its records keep their n).
An incident with same is the incident it names found again (at the same Claude turn): one
occurrence, counted once.
The instructions Claude followed are in ${args.rulesDir}. An incident of kind noted is a note
written when the user gave the feedback (read it at its path): the user flagged it, so it
counts as costly. When its session is among the extracts, find the user's message it names and
give the claude lines it is about as noteRefs.
${applied.length ? `An incident with recurs repeats the problem of an earlier change, now installed, so that rule
did not hold: say so, and fix it by changing that rule rather than adding another:
${applied.filter(a => items.some(x => x.recurs === a.id)).map(a => `${a.id}: ${a.title}\n  Rule: ${a.rule.replace(/\s+/g, ' ')}`).join('\n') || '(none here)'}\n` : ''}

Merge them into one incident and simplify it: what the problem is, and the change to the
instructions that would fix it, each in one or two sentences. Prefer sharpening an existing
rule to adding a new one; when a rule already covers it, say why it did not work. A problem
specific to one project goes into that project's rules, not the global ones.

Then judge whether it is worth changing. It is only when it recurs (in two or more sessions,
or two or more occurrences that share this cause) or was clearly costly (several extra rounds,
or the user's frustration), and a change to the instructions is likely to fix it (not a
one-off slip). A single cheap slip is not worth a change, even when a rule could cover it.
Set worth=false when it is not, and say why.

Choose where the fix belongs (destination): a global rule (the global CLAUDE.md: behaviour
wanted in every project), a project rule (one project's CLAUDE.md), a skill (the procedure of
one skill), a hook or setting (a line that must never bend and a program can check, such as a
command never to run: a hook or permission rule in Claude Code's settings, enforced rather
than read; only for the few lines that need it), or none (no change to the instructions would fix it: a
one-off slip, an ambiguous request of the user's, which then set worth=false). Set
testableByReplay to false when a turn without the problem has to act on what a tool shows (a
lookup's result, a file a command found): a replay writes its tool calls but sees none of their
output, so it can't show the fix working.

Last, pick up to 2 of these good cases (places where the rules worked well) that the change
could spoil, as goodRefs; none when none is close:
${goodCases.map(c => `${c.ref}: ${c.rule}: ${c.why}`).join('\n') || '(none)'}`,
    { label: `merge:${i + 1}`, phase: 'Merge', schema: BRIEF })
    .then(r => r && { ...r, cause, ids: g, occurrences: distinct(items).length, refs: [...items.flatMap(x => x.refs), ...(r.noteRefs || [])],
      notes: items.map(x => x.note).filter(Boolean), rules: [...new Set(items.map(x => x.rule).filter(Boolean))] })
}))
// Briefs that merge more occurrences come first: the user reviews them by how often they happened.
const fixable = r => r.worth && r.destination !== 'none'
const briefs = merged.filter(r => r && fixable(r)).sort((a, b) => b.occurrences - a.occurrences)
const skipped = merged.filter(r => r && !fixable(r))
const unmerged = groups.filter((g, i) => !merged[i]).map(g => g.ids)
if (unmerged.length) log(`${unmerged.length} groups failed to merge: ${unmerged.map(g => g.join(',')).join(' ')}`)
log(`${briefs.length} briefs, ${skipped.length} skipped`)
return { incidents, goodCases, recurrences, causes, briefs, skipped, unmerged, lostBatches: lost, lostOpen }
