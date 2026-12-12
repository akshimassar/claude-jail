// The decisions of draft.js and the occurrences of find.js: each script's marked block of pure
// functions, run on its own (workflow scripts can't export them). Run by test_workflows.py, or
// with node --test.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'

const block = (script, name, names) => {
  const src = readFileSync(new URL(`../${script}`, import.meta.url), 'utf8')
  const m = new RegExp(`// --- ${name} ---\\n([\\s\\S]*?)// --- end ${name} ---`).exec(src)
  assert.ok(m, `${script} has no ${name} block`)
  return new Function(`${m[1]}\nreturn { ${names.join(', ')} }`)()
}
const d = block('draft.js', 'decisions', ['tally', 'outcome', 'verdict', 'repeats', 'generalizes',
  'checkSince', 'removalOutcome', 'removalStatus'])
const f = block('find.js', 'occurrences', ['occurrenceOf', 'distinct', 'markSame', 'isAfter', 'recurrencesOf'])

// Counts as tally makes them: n judged, pass, problem, fresh (new problem).
const c = (n, problem, { pass = n - problem, fresh = 0 } = {}) => ({ n, pass, fail: n - pass, problem, fresh, k: n })

test('tally leaves out samples not judged', () => {
  const s = (pass, problemGone, newProblem = false) => ({ pass, problemGone, newProblem })
  assert.deepEqual(d.tally([s(true, true), s(false, false), s(false, true, true), s(null, false)]),
    { pass: 1, fail: 2, problem: 1, fresh: 1, n: 3, k: 4 })
})

test('outcome of a problem test', () => {
  assert.equal(d.outcome(false, c(3, 0), c(2, 0)), 'not reproduced')
  assert.equal(d.outcome(false, c(1, 1), c(2, 0)), 'unclear')
  assert.equal(d.outcome(false, c(3, 2), c(1, 0)), 'unclear')
  assert.equal(d.outcome(false, c(3, 2), c(2, 1)), 'fixed')
  // At most 1 sample with the problem, but not less often than the current rules.
  assert.equal(d.outcome(false, c(3, 1), c(2, 1)), 'not fixed')
  assert.equal(d.outcome(false, c(3, 3), c(3, 2)), 'not fixed')
  // A new problem in half the samples.
  assert.equal(d.outcome(false, c(3, 3), c(2, 0, { fresh: 1 })), 'not fixed')
})

test('outcome of a good case', () => {
  assert.equal(d.outcome(true, c(2, 0), c(2, 0, { pass: 0 })), 'regressed')
  assert.equal(d.outcome(true, c(2, 0, { pass: 0 }), c(2, 0, { pass: 0 })), 'ok')
  assert.equal(d.outcome(true, c(2, 0), c(2, 0, { pass: 1 })), 'ok')
})

test('verdict over the outcomes, the held-out test aside', () => {
  const r = (outcome, heldOut = false) => ({ outcome, heldOut })
  assert.equal(d.verdict([r('fixed'), r('not fixed', true)]), 'passed')
  assert.equal(d.verdict([r('fixed'), r('not fixed')]), 'partly passed')
  assert.equal(d.verdict([r('not fixed'), r('ok')]), null)
  assert.equal(d.verdict([r('fixed'), r('regressed')]), null)
  assert.equal(d.verdict([r('unclear'), r('not reproduced'), r('fixed', true)]), 'untested')
  assert.equal(d.generalizes([r('fixed'), r('fixed', true)]), 'generalizes')
  assert.equal(d.generalizes([r('fixed')]), null)
})

test('repeats: no seen problem test fixed, the problem still showing', () => {
  const r = (outcome, problem, more = {}) => ({ outcome, good: false, heldOut: false, counts: { draft: c(2, problem) }, ...more })
  assert.equal(d.repeats([r('not fixed', 2)]), true)
  assert.equal(d.repeats([r('not fixed', 2), r('fixed', 0)]), false)
  assert.equal(d.repeats([r('not fixed', 0)]), false)
  assert.equal(d.repeats([r('fixed', 0, { heldOut: true }), r('not fixed', 1)]), true)
})

test('checkSince: none reproduced and at least one clearly absent', () => {
  const t = base => ({ counts: { base } })
  assert.equal(d.checkSince([t(c(3, 0)), t(c(1, 0))]), true)
  assert.equal(d.checkSince([t(c(1, 0)), t(c(0, 0))]), false)
  assert.equal(d.checkSince([t(c(3, 0)), t(c(3, 1))]), false)
})

test('removal outcomes per case and per rule', () => {
  assert.equal(d.removalOutcome({ with: c(3, 0), without: c(3, 2) }), 'needed')
  assert.equal(d.removalOutcome({ with: c(3, 2), without: c(3, 2) }), 'not working')
  assert.equal(d.removalOutcome({ with: c(3, 0), without: c(2, 0) }), 'not needed')
  assert.equal(d.removalOutcome({ with: c(3, 0), without: c(1, 0) }), 'unclear')
  const o = outcome => ({ outcome })
  assert.equal(d.removalStatus([o('not needed'), o('needed')]), 'needed')
  assert.equal(d.removalStatus([o('not needed'), o('not needed')]), 'removal candidate')
  assert.equal(d.removalStatus([o('not needed'), o('not working')]), 'not working')
  assert.equal(d.removalStatus([o('not needed'), o('unclear')]), 'unclear')
  assert.equal(d.removalStatus([]), 'unclear')
})

const inc = (id, refs, more = {}) => ({ id, refs, ...more })

test('occurrences: one per Claude turn, a note its own', () => {
  const xs = [inc('F1', ['s1:5'], { turn: 4 }), inc('F2', ['s1:9'], { turn: 9 }),
    inc('F3', ['s1:6'], { turn: 4 }), inc('F4', ['s2:6']), inc('N1', [], { note: '/n/2026-12-12-a.md' })]
  assert.deepEqual(xs.map(f.occurrenceOf), ['s1:4', 's1:9', 's1:4', 's2:6', '/n/2026-12-12-a.md'])
  f.markSame(xs)
  assert.deepEqual(xs.map(x => x.same), [undefined, undefined, 'F1', undefined, undefined])
  assert.deepEqual(f.distinct(xs).map(x => x.id), ['F1', 'F2', 'F4', 'N1'])
})

test('isAfter: strictly after since; notes by day', () => {
  const starts = { s1: '2026-12-11T10:00:00Z', s2: '2026-12-11T19:00:00.000Z', s3: '2026-12-12T01:00:00Z' }
  const since = '2026-12-11T10:00:00Z'
  assert.equal(f.isAfter(inc('a', ['s1:2']), since, starts), false)
  assert.equal(f.isAfter(inc('a', ['s2:2']), since, starts), true)
  assert.equal(f.isAfter(inc('a', ['gone:2']), since, starts), false)
  assert.equal(f.isAfter(inc('n', [], { note: '/n/p/2026-12-11-x.md' }), since, starts), false)
  assert.equal(f.isAfter(inc('n', [], { note: '/n/p/2026-12-12-x.md' }), since, starts), true)
  // A since with no time is a day.
  assert.equal(f.isAfter(inc('a', ['s2:2']), '2026-12-11', starts), false)
  assert.equal(f.isAfter(inc('a', ['s3:2']), '2026-12-11', starts), true)
})

test('recurrencesOf counts occurrences after since, the rest as earlier', () => {
  const starts = { s0: '2026-12-01T10:00:00Z', s1: '2026-12-12T10:00:00Z' }
  const xs = [inc('F1', ['s1:5'], { turn: 4, recurs: 'A' }), inc('F2', ['s0:7'], { turn: 7, recurs: 'A' }),
    inc('F3', ['s1:6'], { turn: 4, recurs: 'A' }), inc('F4', ['s1:9'], { turn: 9, recurs: null }),
    inc('N1', [], { note: '/n/2026-12-13-x.md', recurs: 'A' })]
  const applied = [{ id: 'A', title: 'a', since: '2026-12-11T12:00:00Z' }, { id: 'B', title: 'b', since: '2026-12-11' }]
  assert.deepEqual(f.recurrencesOf(xs, applied, starts), [{ id: 'A', title: 'a', since: '2026-12-11T12:00:00Z',
    incidents: ['F1', 'N1'], sessions: ['s1', '/n/2026-12-13-x.md'], earlier: ['F2'] }])
})
