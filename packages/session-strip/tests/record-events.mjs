import fc from 'fast-check'

export const id = fc.constantFrom('1', '2', '3', '__proto__', '')
const words = fc.oneof(fc.constantFrom('', 'yes', 'Make the login test pass today', 'Build it', 'Test it'), fc.string({ maxLength: 20 }))
const status = fc.constantFrom('pending', 'in_progress', 'completed', 'deleted', 'nonsense', '')
const shape = fc.constantFrom('look', 'change', 'run', 'helper')
const outcome = fc.constantFrom('passed', 'failed', 'stopped')
const stepId = fc.constantFrom('', 'plan:1', 'plan:2', 'task:1', 'grouped:1', 'grouped:2')
const position = fc.integer({ min: -2, max: 8 })
const of = (kind, fields = {}) => fc.record({ kind: fc.constant(kind), ...fields })

export const event = fc.oneof(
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
