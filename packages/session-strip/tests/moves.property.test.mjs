import { test } from 'node:test'
import assert from 'node:assert/strict'
import fc from 'fast-check'
import { CLOSED, showMore, shownOf } from '../hooks/drill.ts'
import { record } from '../hooks/journal.ts'
import { isPlanned, movesOf, stepMarksOf } from '../hooks/moves.ts'
import { EMPTY_JOURNAL, isSetAside } from '../hooks/steps.ts'
import { doingOf, planOf, stepsOf } from '../hooks/view.ts'
import { event } from './record-events.mjs'

const RUNS = { numRuns: 3000 }
const history = fc.array(event, { maxLength: 30 })
const holds = (name, check) => test(name, () => fc.assert(fc.property(history, events => check(events.reduce(record, EMPTY_JOURNAL))), RUNS))

holds('while working, only the move that holds the current step is marked', journal => {
  const marked = movesOf(journal, true).filter(move => move.mark === 'now')
  const current = stepsOf(journal).find(step => step.status === 'in_progress') ?? stepsOf(journal).find(step => step.status === 'paused' && step.id === journal.currentStepId && !isSetAside(journal.steps.find(item => item.id === step.id) ?? step))
  assert.ok(marked.length <= 1)
  const plan = planOf(journal)
  const hasOld = journal.steps.some(step => step.isFromLastAsk)
  const fresh = plan.filter(step => !step.isFromLastAsk)
  const mayLead = hasOld && fresh.length > 0 ? fresh : hasOld ? plan : stepsOf(journal)
  const isLeading = mayLead.some(step => step.id === current?.id)
  if (isPlanned(journal) && current && isLeading) assert.ok(marked[0]?.steps.some(step => step.id === current.id))
  if (isPlanned(journal) && hasOld && fresh.length > 0) assert.ok(marked[0]?.steps.some(step => fresh.some(({ id }) => id === step.id)))
  if (isPlanned(journal) && hasOld && fresh.length === 0 && !isLeading) assert.equal(marked.length, 0)
  if (!isPlanned(journal)) assert.equal(marked.length, 1)
})

holds('once work stops no move is marked as under way', journal => {
  const moves = movesOf(journal, false)
  assert.ok(moves.every(move => move.mark !== 'now' && !stepMarksOf(move).includes('now')))
})

holds('every step of a plan is in one move, but for finished steps of a plan that was given up', journal => {
  if (!isPlanned(journal)) return
  const inMoves = movesOf(journal, true).flatMap(move => move.steps.map(step => step.id))
  const givenUpAt = journal.steps.findLastIndex(step => step.aside === 'before')
  const isLeftOut = id => journal.steps.some((step, index) => step.id === id && step.origin === 'plan' && (step.aside === 'before' || (step.status === 'completed' && index < givenUpAt)))
  assert.equal(new Set(inMoves).size, inMoves.length)
  assert.deepEqual(stepsOf(journal).map(step => step.id).filter(id => !inMoves.includes(id) && !isLeftOut(id)), [])
})

holds('there are one to three moves, each with its own id, words, and a bar piece for each step', journal => {
  const moves = movesOf(journal, true)
  assert.ok(moves.length >= 1 && moves.length <= 3)
  assert.equal(new Set(moves.map(move => move.id)).size, moves.length)
  for (const move of moves) {
    assert.ok(move.label.trim() !== '')
    assert.equal(stepMarksOf(move).length, Math.max(1, move.steps.length))
  }
  assert.ok(doingOf(journal).trim() !== '')
})

test('steps of one name, or that differ only in what is hidden, each keep a row', () => {
  const rows = (...items) => movesOf(record(EMPTY_JOURNAL, { kind: 'planned', items }), true).flatMap(move => move.steps.map(step => `${step.status} ${step.title}`))
  assert.deepEqual(rows({ title: 'A', status: 'completed' }, { title: 'A', status: 'pending' }), ['completed A', 'pending A'])
  assert.deepEqual(rows({ title: 'Rotate password: A', status: 'in_progress' }, { title: 'Rotate password: B', status: 'pending' }), ['in_progress Rotate password: [hidden]', 'pending Rotate password: [hidden]'])
})

test('an open move shows its current step, and presses for more bring back every step', () => {
  const steps = fc.array(fc.constantFrom('pending', 'completed'), { minLength: 1, maxLength: 40 })
  fc.assert(
    fc.property(steps, fc.nat(39), (statuses, at) => {
      const held = statuses.map((status, index) => ({ id: String(index), status: index === at ? 'in_progress' : status }))
      let drill = CLOSED
      let shown = shownOf(held, drill.pages)
      if (at < held.length) assert.ok(shown.steps.some(step => step.status === 'in_progress'))
      while (shown.hasEarlier || shown.hasLater) {
        assert.ok(shown.steps.length < held.length)
        drill = showMore(drill)
        shown = shownOf(held, drill.pages)
      }
      assert.deepEqual(shown.steps, held)
    }),
    RUNS,
  )
})
