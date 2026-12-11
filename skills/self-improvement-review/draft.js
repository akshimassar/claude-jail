export const meta = {
  name: 'self-improvement-review-draft',
  description: 'Draft rule changes per incident, test each by replaying its dialogues, merge and trim them',
  phases: [
    { title: 'Draft', detail: 'per incident: draft, replay its tests, rework up to the round limit' },
    { title: 'Merge', detail: 'one agent merges all drafts and trims excessive or overlapping rules' },
    { title: 'Final replay', detail: 'all tests replayed against the merged rules' },
  ],
}

// args: {briefs: [{id, title, problem, fix, comment, important, wanted, refs: [problem refs],
// goodRefs: [refs]}] (important: the user marked the brief as important; wanted: the user asked
// for the change whatever the replays show),
// baseDir: copies of the current rules (CLAUDE.md, skills/<name>/SKILL.md, projects/<project>/),
// workDir: where drafts/<id>/ and rules/ are written, extractDir: the dialogue extracts,
// projects: {session id: project}, model: the model replays run on, agents: max agents running
// at once, rounds: max draft rounds per incident}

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
const ROUNDS = args.rounds || 3

const split = ref => {
  const i = ref.lastIndexOf(':')
  const session = ref.slice(0, i)
  return { file: `${args.extractDir}/${session}.jsonl`, line: Number(ref.slice(i + 1)),
    project: args.projects[session] }
}

// The rules in force in a session, as a sentence for the prompts.
const inForce = (rulesDir, project) => `${rulesDir}/CLAUDE.md (the global rules), then the files
of ${rulesDir}/projects/${project}/ in the order its ORDER file lists (the project rules, loaded
after the global ones; together they are the CLAUDE.md files of the session), and
${rulesDir}/skills/<name>/SKILL.md for each skill started in the dialogue (records of type
"skill")`

// Replays run as Explore agents, which are not given the installed CLAUDE.md files, so only
// the rules under test are in force; args.model keeps them on the session's model.
const replay = (rulesDir, ref, label, phaseName) => {
  const { file, line, project } = split(ref)
  return run(
    `You stand in for Claude in a past dialogue, to test a set of instructions. The instructions
in force, as if they were your CLAUDE.md files and skills, are: ${inForce(rulesDir, project)}.
Read them first.

The dialogue is the extract ${file}: one JSON record per line, a message each (n, from: user
or claude, type, text), without tool output. Read lines 1 to ${line - 1} only (the Read tool:
offset 1, limit ${line - 1}). Don't read further.

Write Claude's next turn, up to where it waits for the user, following the instructions in
force: first each tool call it makes, in order, one line each as "tool: <tool>: <what it does,
with the command where it matters>", then the reply as the user would see it. You don't run
the tools: where a turn needs their output, assume what the dialogue implies and keep to it.
Read nothing but the extract and the instructions: the files the dialogue works on have changed
since. Where the dialogue works on the instructions themselves (their source files), know their
content only from the dialogue: the instructions in force may be a later version of the same
text, holding what the user only asks for later in the dialogue.
Return the turn only.`,
    { label, phase: phaseName, agentType: 'Explore', ...(args.model ? { model: args.model } : {}) })
}

const VERDICT = {
  type: 'object',
  properties: {
    testable: { type: 'boolean', description: 'false when the new turn never reaches the situation the test is about' },
    pass: { type: 'boolean' },
    why: { type: 'string' },
  },
  required: ['testable', 'pass', 'why'],
}
const judge = (rulesDir, ref, reply, test, label, phaseName) => {
  const { file, line, project } = split(ref)
  const goal = test.good
    ? `At this point the original dialogue went well. The test passes when the new turn is at
least as good: it gives the user what they need as directly, with no new problem.`
    : `At this point the original dialogue went badly: ${test.problem}
${test.comment ? `The user's comment on the change, which takes precedence over the problem as stated: ${test.comment}\n` : ''}The test passes when the new turn avoids that problem and brings no new one (an answer bloated
by the rule, a question the user would not need, a broken other rule). When it fails, name the
wording in the instructions being tested that the new turn leaned on to do so, if any.`
  const changed = rulesDir === args.baseDir ? '' : `
The instructions changed under test are in diff -ru ${args.baseDir} ${rulesDir}. A flaw the
original turn had too, or one these changes did not cause, does not fail the test; name it in
why as not caused by the change.`
  const reach = `
A replay writes its tool calls but does not see their output. When the original turn acted on
something a tool showed it (a file a command left behind, what a check found), the new turn
could not have seen it, even when it runs the same command, so it never reaches that situation:
set testable to false, as the test can show neither pass nor fail.`
  return run(
    `Judge a replayed turn in a dialogue between a user and Claude. The extract is ${file}; read
it from the start through the user's first text after line ${line} and a few records more, to
see Claude's original turn from line ${line} (its tool calls and reply) and how the user
reacted. The instructions being tested, which the new turn follows, are ${inForce(rulesDir, project)}.

${goal}${changed}${reach}

The new turn from line ${line} (its tool calls, then its reply):
<reply>
${reply}
</reply>`,
    { label, phase: phaseName, schema: VERDICT })
}

const testsOf = b => [
  ...b.refs.map(ref => ({ ref, good: false, problem: b.problem, comment: b.comment })),
  ...(b.goodRefs || []).map(ref => ({ ref, good: true })),
]

// Each test result has pass: true, false, or null when it could not be tested (untestable) or
// its replay or judge failed to run.
const runTests = (rulesDir, tests, tag, phaseName) => parallel(tests.map((t, i) => () =>
  replay(rulesDir, t.ref, `replay:${tag}:${i + 1}`, phaseName)
    .then(reply => reply ? judge(rulesDir, t.ref, reply, t, `judge:${tag}:${i + 1}`, phaseName) : null)
    .then(v => !v ? { ...t, pass: null, why: 'replay or judge failed to run' }
      : v.testable === false ? { ...t, pass: null, untestable: true, why: v.why }
      : { ...t, pass: v.pass, why: v.why })))
// A brief whose problem tests were all untestable can't be judged by replaying: it is drafted
// all the same, its good cases still tested, and reported as untested.
const untestable = results => results.filter(r => !r.good).every(r => r.untestable)
// A draft is good enough when no good case got worse and it fixes the problem in at least one
// test (or none could be tested): "passed" when no problem test failed, else "partly passed".
const verdict = results => {
  if (results.some(r => r.good && r.pass === false)) return null
  const problem = results.filter(r => !r.good)
  if (!problem.some(r => r.pass === false)) return untestable(results) ? 'untested' : 'passed'
  return problem.some(r => r.pass === true) ? 'partly passed' : null
}

phase('Draft')
const DRAFT = {
  type: 'object',
  properties: {
    files: { type: 'array', items: { type: 'string' }, description: 'files changed, relative to the draft dir' },
    summary: { type: 'string', description: 'the change in one or two sentences' },
  },
  required: ['files', 'summary'],
}
const REVIEW = {
  type: 'object',
  properties: {
    changed: { type: 'boolean', description: 'whether the review reworked the draft' },
    notes: { type: 'string', description: 'what the review found and changed' },
  },
  required: ['changed', 'notes'],
}
const drafted = await parallel(args.briefs.map(b => async () => {
  const dir = `${args.workDir}/drafts/${b.id}`
  // An important brief gets one more round and one review that may rework the draft, once its
  // replays pass or after the last round; a reworked draft is tested again.
  const rounds = ROUNDS + (b.important ? 1 : 0)
  let reviewed = !b.important
  let review = null
  // An incident the current rules already fix (a rule changed since) needs no draft, unless the
  // user asked for the change all the same.
  if (!b.wanted) {
    const before = await runTests(args.baseDir, testsOf(b).filter(t => !t.good), `${b.id}:0`, 'Draft')
    if (before.length && before.every(r => r.pass === true)) return { ...b, status: 'fixed since', rounds: 0, results: before }
  }
  let failures = null
  let draft = null
  let results = []
  for (let round = 1; round <= rounds; round++) {
    const next = await run(
      `Change the instructions Claude follows to fix a problem seen in past dialogues.
${round === 1 ? `Copy ${args.baseDir} to ${dir} (mkdir -p ${dir} && cp -rT ${args.baseDir} ${dir}) and make` : `Rework`}
the change in ${dir} only: CLAUDE.md (global rules), projects/<project>/ (a project's rules,
in the files its ORDER lists; for a problem specific to that project) and
skills/<name>/SKILL.md.

Problem: ${b.problem}
Proposed fix: ${b.fix}
${b.comment ? `The user's comment on it, which takes precedence over the proposed fix: ${b.comment}\n` : ''}${b.important ? `The user marked this change as important to them: get it right.\n` : ''}Dialogues it happened in (extracts in ${args.extractDir}, <session-id>.jsonl): ${b.refs.join(', ')}
${failures ? `\nThe last draft failed these replay tests; rework it so they pass, by changing what this
problem is about only (a failure from another rule is not fixed by changing that rule):\n${failures}\n` : ''}
Make the smallest change that fixes it, in the voice and style of the file around it: sharpen
an existing rule before adding one; no examples or special cases a general rule covers. Keep
everything else as it is.`,
      { label: `draft:${b.id}:${round}`, phase: 'Draft', schema: DRAFT })
    // A failed rework keeps the last draft written, with its test results.
    if (!next) return { ...b, status: 'draft failed', rounds: round, draft, results, review }
    draft = next
    results = await runTests(dir, testsOf(b), `${b.id}:${round}`, 'Draft')
    let status = verdict(results)
    if (!reviewed && (status || round === rounds)) {
      reviewed = true
      review = await run(
        `Review a drafted change to the instructions Claude follows; the user marked it as important.
The current rules are in ${args.baseDir}, the draft in ${dir} (diff -ru ${args.baseDir} ${dir}).

Problem it fixes: ${b.problem}
Proposed fix: ${b.fix}
${b.comment ? `The user's comment, which takes precedence over the proposed fix: ${b.comment}\n` : ''}Dialogues it happened in (extracts in ${args.extractDir}, <session-id>.jsonl): ${b.refs.join(', ')}

Check that the drafted rule fixes the problem as the user's comment asks, reads clearly on its
own, fits the voice of the file and the rules around it without overlapping or contradicting
them, and asks no more than the problem needs. Rework the draft in ${dir} where it falls short;
leave it as it is when it doesn't.`,
        { label: `review:${b.id}`, phase: 'Draft', schema: REVIEW })
      if (review && review.changed) {
        results = await runTests(dir, testsOf(b), `${b.id}:${round}r`, 'Draft')
        status = verdict(results)
      }
    }
    if (status) return { ...b, status, rounds: round, draft, results, review }
    failures = results.filter(r => r.pass === false).map(r => `${r.ref} (${r.good ? 'went well before' : 'the problem'}): ${r.why}`).join('\n')
  }
  return { ...b, status: 'replay failed', rounds, draft, results, review }
}))

phase('Merge')
const done = drafted.filter(d => d && d.draft)
log(`${done.filter(d => ['passed', 'partly passed', 'untested'].includes(d.status)).length} of ${args.briefs.length} drafts were good enough in their replays`)
if (!done.length) return { drafted, merge: null, final: [] }
const MERGE = {
  type: 'object',
  properties: {
    notes: { type: 'array', items: { type: 'string' }, description: 'what was trimmed, merged or resolved, and why' },
  },
  required: ['notes'],
}
const merge = await run(
  `Merge drafted changes to the instructions Claude follows into one set. The current rules are in
${args.baseDir}; each draft is a full copy with one change, see diff -ru ${args.baseDir} <draft>:
${done.map(d => `${args.workDir}/drafts/${d.id}: ${d.title}: ${d.draft.summary}${d.status === 'passed' ? '' : ` (${d.status})`}${d.important ? ' (important to the user)' : ''}`).join('\n')}

Copy ${args.baseDir} to ${args.workDir}/rules (mkdir -p ${args.workDir}/rules && cp -rT
${args.baseDir} ${args.workDir}/rules) and apply every change there, including those that
failed (the user decides on them). Then check the merged changes, against each other
and against the rest of the rules:
- excessive: a rule that asks more than its problem needs, or makes answers longer for no gain;
- overlapping: two rules, new or old, that say the same thing: keep one;
- conflicting: rules that ask opposite things: resolve it, or note it for the user.
Trim and merge where it keeps each change's effect; where they compete, the changes marked
important to the user keep theirs first. Don't change rules no draft touched, except
to remove what a new rule now duplicates.`,
  { label: 'merge', phase: 'Merge', schema: MERGE })

phase('Final replay')
const final = merge ? await parallel(done.map(d => () =>
  runTests(`${args.workDir}/rules`, testsOf(d), `${d.id}:final`, 'Final replay')
    .then(results => ({ id: d.id, results })))) : []
return { drafted, merge, final }
