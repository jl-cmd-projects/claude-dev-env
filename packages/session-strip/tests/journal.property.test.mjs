import { test } from 'node:test'
import assert from 'node:assert/strict'
import fc from 'fast-check'
import { record, stuckOn } from '../hooks/journal.ts'
import { EMPTY_JOURNAL, isSetAside, planIn } from '../hooks/steps.ts'

const RUNS = { numRuns: 3000 }

const id = fc.constantFrom('1', '2', '3', '__proto__', '')
const words = fc.oneof(fc.constantFrom('', 'yes', 'Make the login test pass today', 'Build it', 'Test it'), fc.string({ maxLength: 20 }))
const status = fc.constantFrom('pending', 'in_progress', 'completed', 'deleted', 'nonsense', '')
const shape = fc.constantFrom('look', 'change', 'run', 'helper')
const outcome = fc.constantFrom('passed', 'failed', 'stopped')
const stepId = fc.constantFrom('', 'plan:1', 'plan:2', 'task:1', 'grouped:1', 'grouped:2')
const position = fc.integer({ min: -2, max: 8 })
const of = (kind, fields = {}) => fc.record({ kind: fc.constant(kind), ...fields })

const event = fc.oneof(
  of('planned', { items: fc.array(fc.record({ title: words, status }), { maxLength: 6 }), isTodoList: fc.boolean() }),
  of('moved', { isAdvance: fc.boolean(), done: fc.array(position, { maxLength: 3 }), start: position }),
  of('taskAdded', { id, title: words }),
  of('taskChanged', { id, title: words, status, isHelper: fc.boolean() }),
  of('tasksFound', { tasks: fc.array(fc.record({ id, title: words, status }), { maxLength: 4 }) }),
  of('prompted', { goal: words, request: words, isCommand: fc.boolean() }),
  of('turnStarted'),
  of('turnEnded', { isAnswered: fc.boolean(), isStopped: fc.boolean(), question: words }),
  of('actionStarted', { id, shape, label: words, place: words, attempt: id }),
  of('actionEnded', { id, shape, outcome, helperId: id }),
  of('helperStarted', { helperId: id, callId: id, parentId: id, name: words }),
  of('helperNamed', { helperId: id, name: words }),
  of('helperCalled', { helperId: id }),
  of('helperEnded', { helperId: id, outcome }),
  of('asked', { question: words }),
  of('answered'),
  of('waited', { on: words }),
  of('said', { intention: words, learned: words }),
  of('labelled', {
    ask: fc.integer({ min: 0, max: 3 }),
    batch: fc.array(id, { maxLength: 3 }),
    learnedStepId: stepId,
    adds: words,
    moves: fc.array(fc.record({ label: words, stepIds: fc.array(stepId, { maxLength: 3 }) }), { maxLength: 3 }),
    shortSteps: fc.array(fc.record({ stepId, short: words }), { maxLength: 3 }),
    askedInStepId: stepId,
    doing: words,
    title: words,
    isNewStep: fc.boolean(),
    learned: words,
  }),
)

const frozen = held => {
  if (typeof held === 'object' && held !== null) Object.values(held).forEach(frozen)
  return Object.freeze(held)
}
const isUnique = ids => new Set(ids).size === ids.length

test('any run of events keeps one step under way, unique ids and the record it was given', () => {
  fc.assert(
    fc.property(fc.array(event, { maxLength: 30 }), events => {
      let journal = frozen(structuredClone(EMPTY_JOURNAL))
      for (const each of events) {
        journal = frozen(record(journal, each))
        assert.ok(journal.steps.filter(step => step.status === 'in_progress').length <= 1)
        assert.ok(isUnique(journal.steps.map(step => step.id)))
        assert.ok(isUnique(journal.actions.map(action => action.id)))
        assert.ok(isUnique(journal.actions.flatMap(action => action.helpers.map(helper => helper.id))))
        assert.ok(journal.actions.every(action => action.outcome === 'running' || action.helpers.every(helper => !helper.isRunning)))
        if (each.kind === 'actionStarted') assert.notEqual(journal.steps.find(step => step.id === journal.actions.at(-1).stepId).status, 'completed')
        const aside = journal.steps.filter(isSetAside)
        assert.ok(aside.every(step => step.origin === 'plan' && (step.status === 'pending' || step.status === 'paused')))
        if (each.kind === 'turnEnded' && each.isStopped) assert.ok(planIn(journal).every(step => step.status !== 'in_progress' || !step.title))
        stuckOn(journal)
      }
    }),
    RUNS,
  )
})

test('a call from a helper never adds to the work the agent did itself', () => {
  fc.assert(
    fc.property(fc.array(event, { maxLength: 30 }), id, (events, helperId) => {
      const before = events.reduce(record, EMPTY_JOURNAL)
      const after = record(before, { kind: 'helperCalled', helperId })
      const own = journal => journal.actions.filter(action => action.helpers.length === 0).map(action => action.id)
      assert.ok(own(after).every(held => own(before).includes(held)))
    }),
    RUNS,
  )
})

test('the record holds the latest 400 actions', () => {
  const many = Array.from({ length: 450 }, (_, at) => ({ kind: 'actionStarted', id: `${at}`, shape: 'look', label: '', place: '', attempt: '' }))
  const { actions } = many.reduce(record, EMPTY_JOURNAL)
  assert.deepEqual([actions.length, actions[0].id], [400, '50'])
})

test('an action stays past the limit while its helper runs, with its name and call count', () => {
  const start = (id, label = '') => ({ kind: 'actionStarted', id, shape: 'helper', label, place: '', attempt: '' })
  const many = from => Array.from({ length: 450 }, (_, at) => start(`${from}${at}`))
  const called = { kind: 'helperCalled', helperId: 'h1' }
  const spawned = { kind: 'helperStarted', helperId: 'h1', callId: 'survey', parentId: '', name: '' }
  const running = [start('survey', 'Helper: survey'), spawned, called, ...many('a'), called].reduce(record, EMPTY_JOURNAL)
  assert.deepEqual([running.actions.length, running.actions[0].label, running.actions[0].helperCalls], [401, 'Helper: survey', 2])
  const closed = [{ kind: 'helperEnded', helperId: 'h1', outcome: 'passed' }, ...many('b')].reduce(record, running)
  assert.deepEqual([closed.actions.length, closed.actions[0].id], [400, 'b50'])
})
