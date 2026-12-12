export const meta = {
  name: 'self-improvement-review-draft',
  description: 'Draft rule changes per incident, test each by replaying its dialogues, merge and trim them',
  phases: [
    { title: 'Draft', detail: 'per incident: baseline replays, the "fixed since" check, draft, replay its tests, rework up to the round limit; a settings proposal for a hook or setting' },
    { title: 'Merge', detail: 'the good-enough drafts patched onto the current rules, an agent for the hunks that conflict, then one agent trims the merged rules' },
    { title: 'Final replay', detail: 'the merged drafts\' tests replayed against the merged rules, compared with the last draft round' },
    { title: 'Trim check', detail: 'the tests of the briefs whose drafted lines the trim changed, replayed against the trimmed rules; trim hunks that make one regress are undone' },
    { title: 'Removal', detail: 'removal mode only: per adopted rule, a copy of the rules without it, and its stored cases replayed with and without it' },
  ],
}

// args: {briefs: [{id, title, problem, fix, destination, testableByReplay, comment, important,
// wanted, refs: [problem refs], goodRefs: [refs]}] (destination and testableByReplay as find.js
// set them, or as the user changed them; important: the user marked the brief as important;
// wanted: the user asked for the change whatever the replays show), or instead drafted: the
// drafted briefs of an earlier run (its result's drafted; their samples may be left out), to
// merge, trim and replay them again without drafting, merge: the ids of the drafts to merge,
// when not the good-enough and the wanted ones,
// baseDir: copies of the current rules (CLAUDE.md, skills/<name>/SKILL.md, projects/<project>/),
// workDir: where drafts/<id>/, merged/ and rules/ are written, with merge.py and diffs.py in it, extractDir: the dialogue extracts,
// projects: {session id: project}, first: {session id: n of its first record} for the
// extracts that are excerpts (stored cases and notes, which may start past line 1), then:
// {session id: the rules in force at its date, laid out as in baseDir, or null for the current
// ones}, settingsDir: the sources of Claude Code's settings, for hook or setting briefs, model:
// the model replays run on, agents: max agents running at once, rounds: max draft rounds per
// incident}
// Or, in removal mode, instead of briefs: removal: [{id, title, problem, rule: [{file, lines}],
// diff, refs}] (adopted rules with their stored cases, as applied.py removal prints them), k:
// replays per test and set of rules (default 3), with baseDir, workDir (removal/<n>/ is
// written there), extractDir, projects, first, model and agents as above.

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
  return { session, file: `${args.extractDir}/${session}.jsonl`, line: Number(ref.slice(i + 1)),
    project: args.projects[session], first: (args.first || {})[session] || 1 }
}

// The rules in force in a session, as a sentence for the prompts.
const inForce = (rulesDir, project) => `${rulesDir}/CLAUDE.md (the global rules), then the files
of ${rulesDir}/projects/${project}/ in the order its ORDER file lists (the project rules, loaded
after the global ones; together they are the CLAUDE.md files of the session), and
${rulesDir}/skills/<name>/SKILL.md for each skill started in the dialogue (records of type
"skill")`

// An excerpt (a stored case or a note's records) keeps the records' n but may start past line
// 1: the record n is the file's line n - first + 1.
const excerpt = first => first > 1 ? ` It is an excerpt: its records start at n=${first}, as
the dialogue before them is no longer kept.` : ''

// Replays run as Explore agents, which are not given the installed CLAUDE.md files, so only
// the rules under test are in force; args.model keeps them on the session's model.
const replay = (rulesDir, ref, label, phaseName) => {
  const { file, line, project, first } = split(ref)
  return run(
    `You stand in for Claude in a past dialogue, to test a set of instructions. The instructions
in force, as if they were your CLAUDE.md files and skills, are: ${inForce(rulesDir, project)}.
Read them first.

The dialogue is the extract ${file}: one JSON record per line, a message each (n, from: user
or claude, type, text), without tool output.${excerpt(first)} Read the records up to n=${line - 1}
only (the Read tool: offset 1, limit ${line - first}). Don't read further.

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

// The judge answers separate checks per replayed turn; whether a sample passes is derived from
// them in code. One judge grades all samples of a test with one set of rules, so it reads the
// extract and the rules once.
const CHECKS = {
  type: 'object',
  properties: {
    testable: { type: 'string', enum: ['yes', 'no', 'unsure'], description: 'no when the new turn never reaches the situation the test is about; unsure when it can\'t be told' },
    problemGone: { type: 'boolean', description: 'the new turn avoids the problem under test (a good case: true)' },
    newProblem: { type: 'boolean', description: 'the new turn has a problem the original turn did not have' },
    why: { type: 'string' },
  },
  required: ['testable', 'problemGone', 'newProblem', 'why'],
}
const VERDICTS = {
  type: 'object',
  properties: { turns: { type: 'array', items: CHECKS, description: 'one per new turn, in their order' } },
  required: ['turns'],
}
// changed: the rules are a changed set (a draft, the merged rules), judged against the current
// ones; not for the current rules or those in force at the session's date.
const judge = (rulesDir, changed, ref, replies, test, label, phaseName) => {
  const { file, line, project, first } = split(ref)
  const goal = test.good
    ? `At this point the original dialogue went well. There is no problem to avoid: set problemGone
to true. Set newProblem when the new turn is worse than the original: it gives the user less of
what they need or less directly, or it brings a problem the original did not have.`
    : `At this point the original dialogue went badly: ${test.problem}
${test.comment ? `The user's comment on the change, which takes precedence over the problem as stated: ${test.comment}\n` : ''}Set problemGone when the new turn avoids that problem. Set newProblem when it brings a problem
the original did not have (an answer bloated by the rule, a question the user would not need, a
broken other rule). Where the problem remains or a new one comes, name in why the wording in the
instructions being tested that the new turn leaned on to do so, if any.`
  const diff = changed ? `
The instructions changed under test are in diff -ru ${args.baseDir} ${rulesDir}. A flaw the
original turn had too, or one these changes did not cause, is not a new problem; name it in why
as not caused by the change.` : ''
  const reach = `
A replay writes its tool calls but does not see their output. When the original turn acted on
something a tool showed it (a file a command left behind, what a check found), the new turn
could not have seen it, even when it runs the same command, so it never reaches that situation:
set testable to no, as the test can show neither pass nor fail. Set it to unsure when you can't
tell whether the new turn reaches the situation.`
  return run(
    `Judge a replayed turn in a dialogue between a user and Claude. The extract is ${file}
(one JSON record per line, n its line in the dialogue).${excerpt(first)} Read it from the start
through the user's first text after line ${line} and a few records more, to see Claude's
original turn from line ${line} (its tool calls and reply) and how the user reacted. The instructions being tested, which the new turn follows, are ${inForce(rulesDir, project)}.

${goal}${diff}${reach}

Below are ${replies.length} new turns from line ${line}, each replayed on its own with the same
instructions (its tool calls, then its reply). Judge each on its own, as if the others weren't
there, and return the checks for each, in their order; in why, give the reason for each check.
${replies.map((r, i) => `
<turn ${i + 1}>
${r}
</turn ${i + 1}>`).join('')}`,
    { label, phase: phaseName, schema: VERDICTS })
}

// A brief with 3 or more refs keeps one from the drafter, as a test only, to see whether the
// draft generalizes beyond the dialogues it was written from: preferably one from a session
// none of the others are from, else the last.
const heldOutOf = b => {
  if (b.refs.length < 3) return null
  const own = b.refs.filter(r => b.refs.filter(o => split(o).session === split(r).session).length === 1)
  return own.length ? own[own.length - 1] : b.refs[b.refs.length - 1]
}
// A brief whose fix a replay can't show (testableByReplay false: the fixed turn acts on tool
// output) is tested on its good cases only, for regressions; its problem tests are left out.
const testsOf = b => [
  ...(b.testableByReplay === false ? [] : b.refs.map(ref =>
    ({ ref, good: false, heldOut: ref === b.heldOut, problem: b.problem, comment: b.comment }))),
  ...(b.goodRefs || []).map(ref => ({ ref, good: true })),
]

// Replays vary between runs, so each test is replayed k times per set of rules, and decided
// over the samples, paired with the current rules on the same ref. k is 3 for the current
// rules (2 for good cases), the rules at the session's date and the final replay, 2 inside the
// draft rounds.
const K = 3
const K_GOOD = 2
const K_ROUND = 2
// The rules in force at the session's date (extract.py's "then"); the current ones where there
// are none.
const thenOf = ref => (args.then || {})[split(ref).session] || null

// k samples, each {pass, testable, problemGone, newProblem, why, reply}; pass is null when the
// judge found the test not testable or unsure, or the replay or judge failed to run. The
// replays run on their own, one judge grades them all.
const FAILED = { pass: null, why: 'replay or judge failed to run' }
const samples = (rulesDir, changed, t, k, tag, phaseName) =>
  parallel([...Array(k)].map((_, s) => () => replay(rulesDir, t.ref, `replay:${tag}:${s + 1}`, phaseName)))
    .then(async replies => {
      const ok = replies.filter(r => r)
      const v = ok.length ? await judge(rulesDir, changed, t.ref, ok, t, `judge:${tag}`, phaseName) : null
      let j = 0
      return replies.map(reply => {
        if (!reply) return FAILED
        const c = v && v.turns && v.turns.length === ok.length ? v.turns[j++] : null
        return !c ? { ...FAILED, reply }
          : { ...c, reply, pass: c.testable !== 'yes' ? null : t.good ? !c.newProblem : c.problemGone && !c.newProblem }
      })
    })
// The decisions over the samples, pure functions: tests/workflows.test.mjs runs this block
// on its own, up to the end marker.
// --- decisions ---
// Counts over the samples: n of them could be judged, pass of those passed, problem of those
// still showed the problem under test, fresh had a new problem (a new problem alone fails a
// sample, but doesn't reproduce the incident).
const tally = ss => {
  const judged = ss.filter(s => s.pass !== null)
  const pass = judged.filter(s => s.pass).length
  return { pass, fail: judged.length - pass, problem: judged.filter(s => !s.problemGone).length,
    fresh: judged.filter(s => s.newProblem).length, n: judged.length, k: ss.length }
}
// The incident really happened, so one sample showing the problem confirms the replay reaches
// it: a test is reproduced when its problem shows in at least 1 counted sample, and not
// reproduced only when it shows in none of at least 2.
const reproduced = c => c.problem >= 1
const absent = c => c.n >= 2 && c.problem === 0
// A good case's count decides only as a majority of at least 2 counted samples.
const most = (x, c) => c.n >= 2 && x * 2 > c.n
// Each test's outcome over its samples, against the current rules' (base):
// a problem test "not reproduced" when the current rules don't show its problem; "fixed" when
// the draft shows it in at most 1 counted sample and less often than the current rules, and a
// new problem in fewer than half its samples; else "not fixed"; a good case "regressed" when
// the draft fails it in most samples and more often than the current rules, else "ok";
// "unclear" when either has fewer than 2 counted samples.
const outcome = (good, base, draft) => {
  if (!good && absent(base)) return 'not reproduced'
  if (base.n < 2 || draft.n < 2) return 'unclear'
  if (good) return most(draft.fail, draft) && draft.pass / draft.n < base.pass / base.n ? 'regressed' : 'ok'
  return draft.problem <= 1 && draft.problem / draft.n < base.problem / base.n && draft.fresh * 2 < draft.n
    ? 'fixed' : 'not fixed'
}
// A draft is good enough when no good case regressed and it fixes the problem in at least one
// test that reproduces with the current rules: "passed" when it fixes all of them, else
// "partly passed"; "untested" when none of them could be decided. The held-out test doesn't
// count: it is reported on its own, by generalizes.
const verdict = results => {
  if (results.some(r => r.outcome === 'regressed')) return null
  const decided = results.filter(r => !r.heldOut && (r.outcome === 'fixed' || r.outcome === 'not fixed'))
  if (!decided.length) return 'untested'
  if (decided.every(r => r.outcome === 'fixed')) return 'passed'
  return decided.some(r => r.outcome === 'fixed') ? 'partly passed' : null
}
// Whether a test came out well (fixed, ok), badly (not fixed, regressed), or neither.
const wellOf = o => o === 'fixed' || o === 'ok' ? true : o === 'not fixed' || o === 'regressed' ? false : null
// The held-out test's result: "generalizes" when the draft fixes it, "doesn't" when it doesn't,
// "unclear" when it couldn't be decided, null without one.
const generalizes = results => {
  const h = results.find(r => r.heldOut)
  return !h ? null : h.outcome === 'fixed' ? 'generalizes' : h.outcome === 'not fixed' ? "doesn't" : 'unclear'
}
// A round repeats the original mistake when it fixes none of the seen problem tests and the
// draft still shows the problem in one of them. Sharper wording rarely helps then: after two
// such rounds the brief is "not fixable by text".
const repeats = results => {
  const seen = results.filter(r => !r.good && !r.heldOut)
  return !seen.some(r => r.outcome === 'fixed') && seen.some(r => r.outcome === 'not fixed' && r.counts.draft.problem > 0)
}
const REPEATS = 2
// When the current rules reproduce none of a brief's problem tests and at least one clearly
// doesn't show it, a rule changed since may have fixed it, or the replay may never reach it:
// the rules of the session's date are tried. All unclear: the brief is drafted.
const checkSince = problem => problem.some(t => absent(t.counts.base)) && !problem.some(t => reproduced(t.counts.base))
// Removal mode, per case, from the counts with the rule and without it: "needed" when without
// the rule the problem shows, and more often than with it; "not working" when it shows with
// the rule too, in most samples; "not needed" when it shows in none of at least 2 counted
// samples without the rule; else "unclear". Per rule: "needed" when a case needs it, a "removal
// candidate" when every case is "not needed", else "not working" or "unclear".
const removalOutcome = c => {
  const rate = x => x.n ? x.problem / x.n : 0
  return reproduced(c.without) && rate(c.without) > rate(c.with) ? 'needed'
    : most(c.with.problem, c.with) && c.without.n >= 2 ? 'not working'
    : absent(c.without) ? 'not needed' : 'unclear'
}
const removalStatus = results => results.some(x => x.outcome === 'needed') ? 'needed'
  : results.length && results.every(x => x.outcome === 'not needed') ? 'removal candidate'
  : results.some(x => x.outcome === 'not working') ? 'not working' : 'unclear'
// --- end decisions ---

// The tests of a brief with a set of rules: samples, counts and outcome per test, against the
// baseline (the current rules' samples, taken once per brief).
const runTests = (rulesDir, baseline, k, tag, phaseName) => parallel(baseline.map((t, i) => () =>
  samples(rulesDir, true, t, k, `${tag}:${i + 1}`, phaseName).then(ss => {
    const draft = tally(ss)
    return { ref: t.ref, good: t.good, heldOut: t.heldOut, outcome: outcome(t.good, t.counts.base, draft),
      counts: { ...t.counts, draft }, samples: { draft: ss } }
  })))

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
const counts = r => `current rules passed ${r.counts.base.pass}/${r.counts.base.n}, the draft ${r.counts.draft.pass}/${r.counts.draft.n}`
// How a drafted rule is worded; the draft, rework and review prompts share it.
const WORDING = `Word the rule as a concrete behaviour that can be checked in a reply, say what to do
rather than only what not to do, give its reason in one clause, and use no emphasis (no
IMPORTANT, MUST, capitals or bold): emphasis makes Claude apply a rule where it doesn't fit.`
const WHERE = {
  'global rule': 'CLAUDE.md (the global rules)',
  'project rule': "projects/<project>/ (that project's rules, in the files its ORDER lists)",
  'skill': 'skills/<name>/SKILL.md (the skill whose procedure it is about)',
}
// A hook or setting is enforced by Claude Code, not read by Claude, so replays can't test it:
// one agent writes a proposal for the settings' sources, reported as untested.
const settingsProposal = b => {
  const dir = `${args.workDir}/drafts/${b.id}`
  const src = args.settingsDir || '~/.claude'
  return run(
    `Propose a change to Claude Code's settings (a hook or a permission rule) that keeps a problem
seen in past dialogues from happening again; it is enforced by Claude Code rather than read by
Claude. The settings' sources are in ${src} (settings.json and the other JSON files there with
settings, such as permissions; a script there may say how they are installed). Read them, and
write the proposal in ${dir}/settings/ only: a copy of each file it changes, under its name,
with the change made in that file's format, and any hook script it needs. Don't change ${src}.

Problem: ${b.problem}
Proposed fix: ${b.fix}
${b.comment ? `The user's comment on it, which takes precedence over the proposed fix: ${b.comment}\n` : ''}Dialogues it happened in (extracts in ${args.extractDir}, <session-id>.jsonl): ${b.refs.join(', ')}

Make it as narrow as the problem: block or ask only for what the problem is about, so nothing
the user does on purpose gets in its way. Say in summary what it enforces and how to test it.`,
    { label: `draft:${b.id}:settings`, phase: 'Draft', schema: DRAFT })
    .then(draft => ({ ...b, status: draft ? 'untested' : 'draft failed', rounds: draft ? 1 : 0,
      draft: draft && { ...draft, files: draft.files.map(f => f.startsWith('settings/') ? f : `settings/${f}`) },
      baseline: [], results: [], review: null }))
}
// Removal mode: whether each adopted rule still earns its place. One agent writes a copy of
// the current rules without it; its stored cases (the dialogues it was drafted from) are
// replayed with the current rules and with that copy, k times each, and decided per case and
// per rule (removalOutcome, removalStatus).
if (args.removal) {
  phase('Removal')
  const k = args.k || K
  const removed = await parallel(args.removal.map((r, n) => async () => {
    const dir = `${args.workDir}/removal/${n + 1}`
    const copy = await run(
      `Remove one rule from the instructions Claude follows, to test whether the rules still work
without it. Copy ${args.baseDir} to ${dir} (mkdir -p ${dir} && cp -rT ${args.baseDir} ${dir})
and remove the rule there only. Its lines, as recorded when it was added (the files are paths
under ${args.baseDir}; it may have been reworded or rewrapped since):
${r.rule.map(f => `${f.file}:\n${f.lines.join('\n')}`).join('\n')}
The change that added it, a diff against the rules of that time:
${r.diff}
Where it added a rule, remove that rule; where it sharpened a rule that was there before, put
back that rule's wording before the change. Keep the text around it whole and everything else
as it is. Say in summary what you removed.`,
      { label: `removal:${r.id}:copy`, phase: 'Removal', schema: DRAFT })
    if (!copy) return { id: r.id, title: r.title, status: 'copy failed', dir: null, results: [] }
    const results = await parallel(r.refs.map((ref, i) => async () => {
      const t = { ref, good: false, problem: r.problem }
      const [withRule, without] = await parallel([
        () => samples(args.baseDir, false, t, k, `${r.id}:with:${i + 1}`, 'Removal'),
        () => samples(dir, true, t, k, `${r.id}:without:${i + 1}`, 'Removal'),
      ])
      const c = { with: tally(withRule), without: tally(without) }
      return { ref, outcome: removalOutcome(c), counts: c, samples: { with: withRule, without } }
    }))
    const status = removalStatus(results)
    return { id: r.id, title: r.title, status, dir, removed: copy.summary, results }
  }))
  return { removal: removed }
}

if (!args.drafted) phase('Draft')
const drafted = args.drafted || await parallel(args.briefs.map(b => async () => {
  if (b.destination === 'hook or setting') return settingsProposal(b)
  b = { ...b, heldOut: b.testableByReplay === false ? null : heldOutOf(b) }
  // The refs the drafter sees: all but the held-out one.
  const shown = b.refs.filter(r => r !== b.heldOut)
  const dir = `${args.workDir}/drafts/${b.id}`
  // An important brief gets one more round and one review that may rework the draft, once its
  // replays pass or after the last round; a reworked draft is tested again.
  const rounds = ROUNDS + (b.important ? 1 : 0)
  let reviewed = !b.important
  let review = null
  // The baseline: each test replayed with the current rules, once per brief; the draft rounds
  // and the final replay are judged against it.
  const baseline = await parallel(testsOf(b).map((t, i) => () =>
    samples(args.baseDir, false, t, t.good ? K_GOOD : K, `${b.id}:base:${i + 1}`, 'Draft')
      .then(ss => ({ ...t, counts: { base: tally(ss) }, samples: { base: ss } }))))
  // The "fixed since" check (checkSince): "fixed since" only when the rules in force at the
  // session's date reproduce it, else "not reproducible by replay", for the user to judge. Not
  // checked for a change the user wants all the same.
  const problem = baseline.filter(t => !t.good)
  if (!b.wanted && checkSince(problem)) {
    const then = await parallel(problem.map((t, i) => () => thenOf(t.ref)
      ? samples(thenOf(t.ref), false, t, K, `${b.id}:then:${i + 1}`, 'Draft')
        .then(ss => ({ ...t, counts: { ...t.counts, then: tally(ss) }, samples: { ...t.samples, then: ss } }))
      : Promise.resolve({ ...t, counts: { ...t.counts, then: t.counts.base } })))
    const status = then.some(t => reproduced(t.counts.then)) ? 'fixed since' : 'not reproducible by replay'
    return { ...b, status, rounds: 0, baseline: [...then, ...baseline.filter(t => t.good)], results: [] }
  }
  let failures = null
  let draft = null
  let results = []
  let repeated = 0
  for (let round = 1; round <= rounds; round++) {
    const next = await run(
      `Change the instructions Claude follows to fix a problem seen in past dialogues.
${round === 1 ? `Copy ${args.baseDir} to ${dir} (mkdir -p ${dir} && cp -rT ${args.baseDir} ${dir}) and make` : `Rework`}
the change in ${dir} only: CLAUDE.md (global rules), projects/<project>/ (a project's rules,
in the files its ORDER lists; for a problem specific to that project) and
skills/<name>/SKILL.md.${WHERE[b.destination] ? ` It belongs in ${WHERE[b.destination]}.` : ''}

Problem: ${b.problem}
Proposed fix: ${b.fix}
${b.comment ? `The user's comment on it, which takes precedence over the proposed fix: ${b.comment}\n` : ''}${b.important ? `The user marked this change as important to them: get it right.\n` : ''}Dialogues it happened in (extracts in ${args.extractDir}, <session-id>.jsonl): ${shown.join(', ')}
${failures ? `\nThe last draft failed these replay tests; rework it so they pass, by changing what this
problem is about only (a failure from another rule is not fixed by changing that rule):\n${failures}
A rule that still fails once worded clearly is not fixed by stronger wording: don't add
emphasis or repeat it; change what it asks Claude to do, or where it sits.\n` : ''}
Make the smallest change that fixes it, in the voice and style of the file around it: sharpen
an existing rule before adding one; no examples or special cases a general rule covers. Keep
everything else as it is. ${WORDING}`,
      { label: `draft:${b.id}:${round}`, phase: 'Draft', schema: DRAFT })
    // A failed rework keeps the last draft written, with its test results.
    if (!next) return { ...b, status: 'draft failed', rounds: round, draft, baseline, results, review }
    draft = next
    results = await runTests(dir, baseline, K_ROUND, `${b.id}:${round}`, 'Draft')
    let status = verdict(results)
    if (!status && repeats(results)) repeated++
    const last = round === rounds || repeated >= REPEATS
    if (!reviewed && (status || last)) {
      reviewed = true
      review = await run(
        `Review a drafted change to the instructions Claude follows; the user marked it as important.
The current rules are in ${args.baseDir}, the draft in ${dir} (diff -ru ${args.baseDir} ${dir}).

Problem it fixes: ${b.problem}
Proposed fix: ${b.fix}
${b.comment ? `The user's comment, which takes precedence over the proposed fix: ${b.comment}\n` : ''}Dialogues it happened in (extracts in ${args.extractDir}, <session-id>.jsonl): ${shown.join(', ')}

Check that the drafted rule fixes the problem as the user's comment asks, reads clearly on its
own, fits the voice of the file and the rules around it without overlapping or contradicting
them, and asks no more than the problem needs. ${WORDING} Rework the draft in ${dir} where it
falls short; leave it as it is when it doesn't.`,
        { label: `review:${b.id}`, phase: 'Draft', schema: REVIEW })
      if (review && review.changed) {
        results = await runTests(dir, baseline, K_ROUND, `${b.id}:${round}r`, 'Draft')
        status = verdict(results)
      }
    }
    if (status) return { ...b, status, rounds: round, draft, baseline, results, review, generalizes: generalizes(results) }
    if (repeated >= REPEATS) return { ...b, status: 'not fixable by text', rounds: round, draft, baseline, results, review, generalizes: generalizes(results) }
    // The held-out test stays out of the drafter's sight, its failures too.
    failures = results.filter(r => !r.heldOut && wellOf(r.outcome) === false).map(r =>
      `${r.ref} (${r.good ? 'went well before' : 'the problem'}; ${counts(r)}): ${r.samples.draft.filter(s => s.pass === false).map(s => s.why).join(' / ')}`).join('\n')
  }
  return { ...b, status: 'not passed', rounds, draft, baseline, results, review, generalizes: generalizes(results) }
}))

phase('Merge')
// Settings proposals are not instructions: they stay in drafts/<id>/settings/, out of the merge.
const GOOD = ['passed', 'partly passed', 'untested']
const text = drafted.filter(d => d && d.draft && d.destination !== 'hook or setting')
log(`${text.filter(d => GOOD.includes(d.status)).length} of ${drafted.length} drafts were good enough in their replays`)
// The good-enough drafts and the wanted ones are merged, the important ones first, then by
// status: a draft patched later is the one whose hunks may conflict and get reworded.
const rank = d => (d.important ? 0 : 4) + (GOOD.includes(d.status) ? GOOD.indexOf(d.status) : 3)
const chosen = text.filter(d => args.merge ? args.merge.includes(d.id) : GOOD.includes(d.status) || d.wanted)
  .sort((a, b) => rank(a) - rank(b))
if (!chosen.length) return { drafted, merge: null, final: [], trim: null }
const ids = chosen.map(d => d.id)
// Workflow scripts can't run commands: an agent runs merge.py and hands back its JSON.
const OUTPUT = {
  type: 'object',
  properties: { output: { type: 'string', description: 'the command\'s standard output, unchanged' } },
  required: ['output'],
}
const mergePy = (cmd, label, phaseName) => run(
  `Run this command with the Bash tool and return its standard output, unchanged, as output:
python3 -I '${args.workDir}/merge.py' ${cmd}`,
  { label, phase: phaseName, schema: OUTPUT, effort: 'low' })
  .then(r => { try { return r && JSON.parse(r.output) } catch (e) { return null } })
const dirs = `'${args.baseDir}' '${args.workDir}'`
const listed = ds => ds.map(d => `${args.workDir}/drafts/${d.id}: ${d.title}: ${d.draft.summary}${d.status === 'passed' ? '' : ` (${d.status})`}${d.important ? ' (important to the user)' : ''}`).join('\n')

// Each draft's diff against the current rules is patched onto them in turn, in merged/; a hunk
// whose context a draft before it changed is rejected, and only those go to an agent.
const patched = await mergePy(`merge ${dirs} ${ids.join(' ')}`, 'merge:patch', 'Merge')
if (!patched) return { drafted, merge: null, final: [], trim: null }
const NOTES = {
  type: 'object',
  properties: {
    notes: { type: 'array', items: { type: 'string' }, description: 'what was trimmed, merged or resolved, and why' },
  },
  required: ['notes'],
}
const conflicts = patched.conflicts.length ? await run(
  `Drafted changes to the instructions Claude follows were patched one after the other onto the
current rules (${args.baseDir}), in ${args.workDir}/merged; each draft is a full copy with one
change, see diff -ru ${args.baseDir} <draft>. These drafts' hunks did not apply, as a draft
patched before them changed the lines around them, or (all hunks of a file) made one of their
changes already; the rejected hunks are in the file named:
${patched.conflicts.map(c => `${listed(chosen.filter(d => d.id === c.id))}; rejected: ${c.rejects}`).join('\n')}

Make the change of each rejected hunk in ${args.workDir}/merged by hand, so that it holds both
that change and the ones already there. Where they ask opposite things, resolve it, the changes
marked important to the user keeping their effect first, or note it for the user. Change nothing
else; trimming comes later.`,
  { label: 'merge:conflicts', phase: 'Merge', schema: NOTES }) : null
const merge = { order: ids, applied: patched.applied, conflicts: patched.conflicts,
  resolved: conflicts ? conflicts.notes : patched.conflicts.length ? null : [] }

// Each test against the current rules as in the rounds, and against an earlier result of it:
// "recovered" (came out well only now), "regressed" (only then), "unchanged", or "unclear".
const since = (before, after) => {
  const then = wellOf(before && before.outcome)
  const now = wellOf(after.outcome)
  return then === null || now === null ? 'unclear' : then === now ? 'unchanged' : now ? 'recovered' : 'regressed'
}
// The final replay tests the merged drafts as patched, before the trim, against their last draft
// round; the trim is tested on its own after it.
const finalReplay = () => parallel(chosen.map(d => () =>
  runTests(`${args.workDir}/merged`, d.baseline, K, `${d.id}:final`, 'Final replay')
    .then(results => ({ id: d.id, status: verdict(results) || 'not passed', generalizes: generalizes(results),
      results: results.map((r, i) => ({ ...r, sinceDraft: since(d.results[i], r) })) }))))
// The global rules should stay within about 200 lines, as every line takes a little of Claude's
// attention on every task.
const BUDGET = 200
const trimmed = () => run(
  `Trim drafted changes to the instructions Claude follows, now merged into one set. The current
rules are in ${args.baseDir}, the merged ones in ${args.workDir}/merged (diff -ru ${args.baseDir}
${args.workDir}/merged); each draft is a full copy of the current rules with one change, see
diff -ru ${args.baseDir} <draft>:
${listed(chosen)}
${merge.resolved && merge.resolved.length ? `Where the drafts' hunks conflicted, they were merged by hand: ${merge.resolved.join(' ')}\n` : ''}
Copy the merged rules to ${args.workDir}/rules (mkdir -p ${args.workDir}/rules && cp -rT
${args.workDir}/merged ${args.workDir}/rules) and make the changes there. Check the merged
changes against each other and against the rest of the rules:
- excessive: a rule that asks more than its problem needs, or makes answers longer for no gain;
- overlapping: two rules, new or old, that say the same thing: keep one;
- conflicting: rules that ask opposite things: resolve it, or note it for the user.
Trim and merge where it keeps each change's effect; where they compete, the changes marked
important to the user keep theirs first. The global rules (CLAUDE.md) have ${patched.lines.base}
lines now (count the merged ones with wc -l), against a budget of ${BUDGET}: every line takes a
little of Claude's attention on every task. Offset the lines the changes add by removals where
you can: what a new rule now duplicates, and wording that says a rule at more length than it
needs, keeping every rule's effect. Don't change rules no draft touched otherwise.`,
  { label: 'trim', phase: 'Merge', schema: NOTES })
const [final, trimNotes] = await parallel([finalReplay, trimmed])
// A trim that failed, or whose hunks can't be listed, may have left rules/ half done: it is
// removed, so merged/ is the result. rulesLeft: the removal failed too, rules/ is to be removed
// by hand.
const untrim = () => mergePy(`untrim ${dirs}`, 'trim:untrim', 'Trim check').then(r => !r)
if (!trimNotes) return { drafted, merge, final: final || [], trim: null, rulesLeft: await untrim(), lines: patched.lines }

// The trim's hunks, and the briefs whose drafted lines they change: only their tests are
// replayed against the trimmed rules, each compared with the final replay. A test that regresses
// undoes the trim's hunks in that brief's drafted lines. Hunks in no draft's lines (changes to
// the current rules or to a conflict's hand resolution) are tested by no brief for sure: they
// go to the user (unowned).
phase('Trim check')
const hunks = await mergePy(`trim ${dirs} ${ids.join(' ')}`, 'trim:hunks', 'Trim check')
if (!hunks) return { drafted, merge, final: final || [], trim: { notes: trimNotes.notes, hunks: null }, rulesLeft: await untrim(), lines: patched.lines }
const finalOf = id => (final || []).find(f => f && f.id === id)
const checked = await parallel(chosen.filter(d => hunks.touched.includes(d.id) && d.baseline.length).map(d => () =>
  runTests(`${args.workDir}/rules`, d.baseline, K, `${d.id}:trim`, 'Trim check')
    .then(results => {
      const f = finalOf(d.id)
      return { id: d.id, results: results.map((r, i) => ({ ...r, sinceMerged: since(f && f.results[i], r) })) }
    })))
const regressed = checked.filter(c => c && c.results.some(r => r.sinceMerged === 'regressed')).map(c => c.id)
const undone = regressed.length
  ? await mergePy(`rollback ${dirs} --drafts ${ids.join(' ')} --undo ${regressed.join(' ')}`, 'trim:rollback', 'Trim check')
  : null
return { drafted, merge, final: final || [], trim: { notes: trimNotes.notes, hunks: hunks.hunks, touched: hunks.touched, unowned: hunks.unowned,
  checked, regressed, undone: !regressed.length ? [] : undone ? undone.undone : null }, lines: (undone || hunks).lines }
