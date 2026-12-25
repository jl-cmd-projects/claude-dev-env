import { expect, test } from 'claude-code/testing'

import type { Journal } from '../types'
import { attemptOf } from './calls.ts'
import { record, stuckOn } from './journal.ts'
import type { JournalEvent, Labels } from './journal.ts'
import { HIDDEN } from './redact.ts'
import { EMPTY_JOURNAL, planIn } from './steps.ts'

const FAKE = 'FAKE-not-a-secret-0000'

const run = (events: readonly JournalEvent[], from: Journal = EMPTY_JOURNAL): Journal => events.reduce(record, from)

const asked = (goal: string, isCommand = false): JournalEvent => ({ kind: 'prompted', goal, request: goal, isCommand })
const planned = (...statuses: string[]): JournalEvent => ({ kind: 'planned', items: statuses.map((status, index) => ({ title: `Step ${'ABCDEFGH'[index]}`, status })), isTodoList: false })
const started = (id: string, shape: 'look' | 'run' | 'change' | 'helper' = 'look', label = id): JournalEvent => ({ kind: 'actionStarted', id, shape, label, place: 'Code', attempt: label })
const ended = (id: string, outcome: 'passed' | 'failed' = 'passed', shape: 'look' | 'run' | 'change' | 'helper' = 'look', helperId = ''): JournalEvent => ({ kind: 'actionEnded', id, shape, outcome, helperId })
const task = (id: string, status: string): JournalEvent => ({ kind: 'taskChanged', id, title: '', status })
const spawned = (helperId: string, callId: string): JournalEvent => ({ kind: 'helperStarted', helperId, callId, parentId: '', name: helperId })
const labels = (ask: number, change: Partial<Labels> = {}): Labels => ({ kind: 'labelled', ask, batch: [], learnedStepId: '', adds: '', moves: [], shortSteps: [], askedInStepId: '', doing: '', title: '', isNewStep: false, learned: '', ...change })

const steps = (journal: Journal): string[] => journal.steps.map(step => `${step.status} ${step.title}`)
const actions = (journal: Journal): string[] => journal.actions.map(action => `${journal.steps.find(step => step.id === action.stepId)?.title}: ${action.label} ${action.outcome}`)

test('a scripted run leaves its steps, actions and helpers in the record', () => {
  const journal = run([
    asked('Make the login test pass today'),
    { kind: 'turnStarted' },
    planned('in_progress', 'pending'),
    started('read', 'look', 'Read login.ts'),
    ended('read'),
    started('survey', 'helper', 'Helper: survey'),
    spawned('h1', 'survey'),
    { kind: 'helperCalled', helperId: 'h1' },
    { kind: 'helperCalled', helperId: 'h1' },
    ended('survey', 'passed', 'helper', 'h1'),
    planned('completed', 'in_progress'),
    started('test', 'run', 'Run the tests'),
    ended('test', 'failed', 'run'),
  ])
  expect(steps(journal)).toEqual(['completed Step A', 'in_progress Step B'])
  expect(actions(journal)).toEqual(['Step A: Read login.ts passed', 'Step A: Helper: survey running', 'Step B: Run the tests failed'])
  expect(journal.actions[1]?.helpers).toEqual([{ id: 'h1', isRunning: true }])
  expect(journal.actions[1]?.helperCalls).toBe(2)
  const closed = run([{ kind: 'helperEnded', helperId: 'h1', outcome: 'passed' }, started('left'), { kind: 'turnEnded', isAnswered: true, isStopped: false, question: 'Ship it today?' }], journal)
  expect([closed.actions[1]?.outcome, closed.actions.at(-1)?.outcome]).toEqual(['passed', 'stopped'])
  expect([closed.ending, closed.question]).toEqual(['finished', 'Ship it today?'])
})

test('bug 2: work done before any step starts comes ahead of the planned steps', () => {
  const early = run([planned('completed', 'pending', 'pending'), started('read')])
  expect(steps(early)).toEqual(['completed Step A', 'in_progress ', 'pending Step B', 'pending Step C'])
  expect(steps(run([planned('completed', 'in_progress', 'pending')], early))).toEqual(['completed Step A', 'completed ', 'in_progress Step B', 'pending Step C'])
})

test('work done after a step completes and before the next starts gets a group of its own', () => {
  const underWay = run([planned('in_progress', 'pending'), started('a'), ended('a')])
  const completions: JournalEvent[] = [planned('completed', 'pending'), { kind: 'moved', isAdvance: false, done: [1], start: 0 }]
  for (const completion of completions) {
    const between = run([completion, started('b'), started('c')], underWay)
    expect(steps(between)).toEqual(['completed Step A', 'in_progress ', 'pending Step B'])
    expect(actions(between)).toEqual(['Step A: a passed', ': b running', ': c running'])
    const resumed = run([planned('completed', 'in_progress'), started('d')], between)
    expect(steps(resumed)).toEqual(['completed Step A', 'completed ', 'in_progress Step B'])
    expect(actions(resumed).at(-1)).toBe('Step B: d running')
  }
  const tasked = run([{ kind: 'taskAdded', id: '1', title: 'Build it' }, task('1', 'in_progress'), task('1', 'completed'), started('b')])
  expect(steps(tasked)).toEqual(['completed Build it', 'in_progress '])
})

test('the same plan sent twice keeps the same step under way, steps without words included', () => {
  const items = [{ title: 'Drop it', status: 'deleted' }, { title: '', status: 'in_progress' }, { title: '', status: 'in_progress' }]
  const once = run([{ kind: 'planned', items, isTodoList: false }])
  expect(steps(run([{ kind: 'planned', items, isTodoList: false }], once))).toEqual(steps(once))
})

test('bug 6: one task at a time is under way', () => {
  const two = run([
    { kind: 'taskAdded', id: '1', title: 'Build it' },
    { kind: 'taskAdded', id: '2', title: 'Test it' },
    task('1', 'in_progress'),
    task('2', 'in_progress'),
  ])
  expect(steps(two)).toEqual(['paused Build it', 'in_progress Test it'])
  expect(steps(run([task('2', 'completed')], two))).toEqual(['paused Build it', 'completed Test it'])
  expect(steps(run([task('2', 'deleted'), task('3', 'in_progress')], two))).toEqual(['paused Build it'])
})

test('deleting the current task keeps the work done in it, and new work goes to the paused task', () => {
  const add = (id: string, title: string): JournalEvent => ({ kind: 'taskAdded', id, title })
  const only = run([add('2', 'Test it'), task('2', 'in_progress'), started('a', 'look', 'a'), ended('a')])
  const two = run([add('1', 'Build it'), task('1', 'in_progress'), add('2', 'Test it'), task('2', 'in_progress'), started('a', 'look', 'a'), ended('a')])
  expect(actions(run([task('2', 'deleted'), started('b', 'look', 'b')], two))).toEqual(['Test it: a passed', 'Build it: b running'])
  expect(actions(run([task('2', 'deleted'), { kind: 'turnStarted' }, started('b', 'look', 'b')], two)).at(-1)).toBe('Build it: b running')
  const cleared = run([task('2', 'deleted')], only)
  expect([steps(cleared), cleared.currentStepId]).toEqual([['completed Test it'], ''])
  expect(steps(run([task('2', 'in_progress')], cleared))).toEqual(['completed Test it'])
  expect(steps(run([add('2', 'Test it again')], cleared))).toEqual(['pending Test it again'])
  expect(run([add('3', 'Unstarted'), task('3', 'deleted')], only).steps).toEqual(only.steps)
})

test('a new request starts over, a short follow-up keeps the goal, and the steps of a plan stay', () => {
  const first = run([asked('Make the login test pass today'), planned('completed', 'in_progress'), started('read'), ended('read')])
  const followed = run([asked('yes')], first)
  expect([followed.ask, followed.goal]).toEqual([1, 'Make the login test pass today'])
  const next = run([asked('review the signup page', true)], first)
  expect([next.ask, next.goal]).toEqual([2, 'review the signup page'])
  expect(steps(next)).toEqual(['completed Step A', 'in_progress Step B'])
  expect(actions(next)).toEqual(['Step B: read passed'])
  const fresh = run([planned('completed'), asked('Write the release notes for Friday')], first)
  expect([steps(fresh), fresh.actions, fresh.learned]).toEqual([['completed Step A'], [], ''])
})

test('two helpers started together each keep their own calls, whichever reports first', () => {
  const running = run([
    planned('in_progress'),
    started('one', 'helper'),
    started('two', 'helper'),
    { kind: 'helperCalled', helperId: 'late' },
    spawned('late', 'two'),
    spawned('early', 'one'),
    { kind: 'helperCalled', helperId: 'late' },
  ])
  expect(running.actions.map(action => [action.id, action.helperCalls])).toEqual([['one', 0], ['two', 2]])
  const reported = run([{ kind: 'helperEnded', helperId: 'late', outcome: 'passed' }], running)
  expect(reported.actions.map(action => action.outcome)).toEqual(['running', 'passed'])
})

test('an action with two helpers stays running until both have ended', () => {
  const nested = run([started('survey', 'helper'), spawned('h1', 'survey'), { kind: 'helperStarted', helperId: 'h2', callId: 'none', parentId: 'h1', name: '' }])
  const half = run([{ kind: 'helperEnded', helperId: 'h2', outcome: 'passed' }], nested)
  const whole = run([{ kind: 'helperEnded', helperId: 'h1', outcome: 'passed' }], half)
  expect([half.actions[0]?.outcome, whole.actions[0]?.outcome]).toEqual(['running', 'passed'])
})

test('an interrupted turn stops a helper action that never got its helper, and leaves a running helper alone', () => {
  const cut = run([asked('Make the login test pass today'), started('never', 'helper'), started('survey', 'helper'), spawned('h1', 'survey'), { kind: 'turnEnded', isAnswered: false, isStopped: true, question: '' }])
  expect(cut.actions.map(action => [action.id, action.outcome])).toEqual([['never', 'stopped'], ['survey', 'running']])
  expect(run([asked('review the signup page', true)], cut).actions.map(action => action.id)).toEqual(['survey'])
})

test('a stopped plan shows no running step, leaves with the next request, and comes back when it is picked up', () => {
  const shown = (journal: Journal): string[] => planIn(journal).map(step => `${step.status} ${step.title}`)
  const stop: JournalEvent = { kind: 'turnEnded', isAnswered: false, isStopped: true, question: '' }
  const cut = run([asked('Rebuild the checkout page'), { kind: 'turnStarted' }, planned('in_progress', 'pending'), stop])
  expect(shown(cut)).toEqual(['paused Step A', 'pending Step B'])
  const next = run([asked('What time is it?'), { kind: 'turnStarted' }], cut)
  expect(shown(next)).toEqual([])
  expect(shown(run([stop], next))).toEqual([])
  expect(shown(run([planned('completed', 'in_progress')], next))).toEqual(['completed Step A', 'in_progress Step B'])
})

test('a helper that finishes its task after a stop leaves the other steps set aside', () => {
  const tasks: JournalEvent[] = [{ kind: 'taskAdded', id: '1', title: 'Build it' }, { kind: 'taskAdded', id: '2', title: 'Test it' }]
  const stop: JournalEvent = { kind: 'turnEnded', isAnswered: false, isStopped: true, question: '' }
  const cut = run([asked('Rebuild the checkout page'), { kind: 'turnStarted' }, ...tasks, { kind: 'taskChanged', id: '1', title: '', status: 'in_progress', isHelper: false }, stop])
  const helped = run([{ kind: 'taskChanged', id: '2', title: '', status: 'completed', isHelper: true }], cut)
  expect(planIn(helped).map(step => `${step.status} ${step.title}`)).toEqual(['paused Build it', 'completed Test it'])
  expect(planIn(run([{ kind: 'turnStarted' }], helped)).map(step => step.title)).toEqual(['Test it'])
})

test('the end of a turn leaves a run action running while its helper runs', () => {
  const closed = run([started('msg', 'run'), spawned('h1', 'msg'), { kind: 'turnEnded', isAnswered: true, isStopped: false, question: '' }])
  expect(closed.actions.map(action => [action.id, action.outcome])).toEqual([['msg', 'running']])
})

test('a helper met without its starting call is named once the name arrives', () => {
  const met = run([{ kind: 'helperCalled', helperId: 'h9' }, { kind: 'helperNamed', helperId: 'h9', name: 'Split the branch' }])
  expect(met.actions.map(action => [action.label, action.kind, action.helperCalls])).toEqual([['Helper: Split the branch', 'helper', 1]])
})

test('a helper met before its start arrives takes the name the start carries', () => {
  const met = run([{ kind: 'helperCalled', helperId: 'h9' }, { kind: 'helperStarted', helperId: 'h9', callId: 'gone', parentId: '', name: 'Split the branch' }])
  expect(met.actions.map(action => [action.label, action.helperCalls])).toEqual([['Helper: Split the branch', 1]])
})

test('an empty name leaves a helper open to the proper name', () => {
  const unnamed = run([{ kind: 'helperCalled', helperId: 'h9' }, { kind: 'helperNamed', helperId: 'h9', name: '' }])
  const named = run([{ kind: 'helperNamed', helperId: 'h9', name: 'Split the branch' }], unnamed)
  expect([unnamed.actions[0]?.label, named.actions[0]?.label]).toEqual(['Helper at work', 'Helper: Split the branch'])
})

test('a helper started again under another call stays with the action that first started it', () => {
  const again = run([started('a', 'helper'), spawned('h1', 'a'), { kind: 'helperCalled', helperId: 'h1' }, started('msg', 'run'), spawned('h1', 'msg'), { kind: 'helperCalled', helperId: 'h1' }])
  expect(again.actions.map(action => [action.id, action.helpers.length, action.helperCalls])).toEqual([['a', 1, 2], ['msg', 0, 0]])
})

test('a helper that called before its action named it ends up in that action alone', () => {
  const called: JournalEvent = { kind: 'helperCalled', helperId: 'h1' }
  const early = [started('a', 'helper'), called]
  const named = ended('a', 'passed', 'helper', 'h1')
  for (const rest of [[named, called, spawned('h1', 'a')], [called, named], [spawned('h1', 'a'), called, named], [called, spawned('h1', 'a')]])
    expect(run([...early, ...rest]).actions.map(action => [action.id, action.helpers, action.helperCalls])).toEqual([['a', [{ id: 'h1', isRunning: true }], 2]])
})

test('an action that names a helper another action started leaves it there', () => {
  const again = run([started('a', 'helper'), spawned('h1', 'a'), started('b', 'helper'), ended('b', 'passed', 'helper', 'h1')])
  expect(again.actions.map(action => [action.id, action.outcome, action.helpers.length])).toEqual([['a', 'running', 1], ['b', 'passed', 0]])
})

test('an action whose helper runs reads running, whether the helper start or the end of the action comes first', () => {
  const [begun, start, end] = [started('a', 'helper'), spawned('h1', 'a'), ended('a', 'passed', 'helper')]
  for (const order of [[begun, end, start], [begun, start, end]]) {
    const running = run(order)
    const closed = run([{ kind: 'helperEnded', helperId: 'h1', outcome: 'failed' }], running)
    expect([running.actions[0]?.outcome, closed.actions[0]?.outcome]).toEqual(['running', 'failed'])
  }
})

test('a helper that ended before its start arrives gives its outcome to the action that started it', () => {
  const late = run([started('a', 'helper'), ended('a', 'passed', 'helper'), { kind: 'helperCalled', helperId: 'h1' }, { kind: 'helperEnded', helperId: 'h1', outcome: 'failed' }, spawned('h1', 'a')])
  expect(late.actions.map(action => [action.id, action.outcome, action.helpers])).toEqual([['a', 'failed', [{ id: 'h1', isRunning: false }]]])
})

for (const outcome of ['failed', 'stopped'] as const) {
  test(`a helper that ${outcome} is never overwritten by a launch or another helper that passed`, () => {
    const [begun, start, launched] = [started('a', 'helper'), spawned('h1', 'a'), ended('a', 'passed', 'helper', 'h1')]
    const called: JournalEvent = { kind: 'helperCalled', helperId: 'h1' }
    const closed = (helperId: string, how: 'passed' | 'failed' | 'stopped'): JournalEvent => ({ kind: 'helperEnded', helperId, outcome: how })
    const orders = [
      [begun, start, closed('h1', outcome), launched],
      [begun, start, launched, closed('h1', outcome)],
      [begun, called, closed('h1', outcome), launched],
      [begun, called, closed('h1', outcome), start, launched],
      [begun, start, spawned('h2', 'a'), closed('h1', outcome), launched, closed('h2', 'passed')],
    ]
    for (const order of orders) expect(run(order).actions.map(action => [action.id, action.outcome])).toEqual([['a', outcome]])
    expect(run([begun, start, launched, closed('h1', outcome), called, closed('h1', 'passed')]).actions[0]?.outcome).toBe('passed')
  })
}

test('a call that failed stays failed when its helper passes later', () => {
  const late = run([started('a', 'helper'), spawned('h1', 'a'), ended('a', 'failed', 'helper'), { kind: 'helperEnded', helperId: 'h1', outcome: 'passed' }])
  expect(late.actions[0]?.outcome).toBe('failed')
})

test('the desktop plan tool moves steps by place, and old work stays when the plan is replaced', () => {
  const advanced = run([planned('in_progress', 'pending'), started('make', 'run'), { kind: 'moved', isAdvance: true, done: [], start: 0 }])
  expect(steps(advanced)).toEqual(['completed Step A', 'in_progress Step B'])
  const replaced = run([{ kind: 'planned', items: [{ title: 'Write the notes', status: 'in_progress' }], isTodoList: false }], advanced)
  expect(steps(replaced)).toEqual(['completed Step A', 'in_progress Write the notes'])
  expect(replaced.steps[0]?.origin).toBe('past')
})

test('a task gives the mark back only to the plan step it interrupted', () => {
  const lint: JournalEvent = { kind: 'taskChanged', id: '1', title: 'Fix the lint', status: 'in_progress' }
  const startShip: JournalEvent = { kind: 'moved', isAdvance: false, done: [], start: 3 }
  const beside = run([planned('in_progress', 'pending', 'pending'), startShip, { ...startShip, done: [3], start: 0 }, lint, task('1', 'completed')])
  expect(steps(beside)).toEqual(['paused Step A', 'pending Step B', 'completed Step C', 'completed Fix the lint'])
  expect(beside.currentStepId).toBe('task:1')
  const during = run([planned('in_progress', 'pending', 'pending'), startShip, lint, { kind: 'moved', isAdvance: true, done: [], start: 0 }])
  expect(steps(during).slice(0, 3)).toEqual(['in_progress Step A', 'pending Step B', 'completed Step C'])
})

test('a deleted plan step is never started', () => {
  const plan = run([planned('in_progress', 'deleted', 'pending')])
  expect(steps(run([{ kind: 'moved', isAdvance: false, done: [], start: 2 }], plan))).toEqual(['in_progress Step A', 'pending ', 'pending Step C'])
  expect(steps(run([{ kind: 'moved', isAdvance: true, done: [], start: 2 }], plan))).toEqual(['completed Step A', 'pending ', 'in_progress Step C'])
})

test('the same run failing again is stuck until another run passes', () => {
  const failing = (id: string): JournalEvent[] => [started(id, 'run', 'check'), ended(id, 'failed', 'run')]
  expect(stuckOn(run([planned('in_progress'), ...failing('a')]))).toBeNull()
  const twice = run([planned('in_progress'), ...failing('a'), started('edit', 'change'), ended('edit', 'passed', 'change'), ...failing('b')])
  expect(stuckOn(twice)?.id).toBe('b')
  expect(stuckOn(run([started('other', 'run'), ended('other', 'passed', 'run')], twice))).toBeNull()
})

test('labels for an earlier request are dropped, and a new group takes its batch of actions', () => {
  const grouped = run([asked('Rebuild the checkout page today'), started('a'), ended('a')])
  expect(run([labels(0, { adds: 'late' })], grouped)).toBe(grouped)
  const titled = run([labels(1, { batch: ['a'], title: 'Learn the page' })], grouped)
  const split = run([started('b'), ended('b'), labels(1, { batch: ['b'], title: 'Make the change', isNewStep: true, learned: 'The page loads slowly' })], titled)
  expect(actions(split)).toEqual(['Learn the page: a passed', 'Make the change: b passed'])
  expect(split.steps.map(step => step.learned)).toEqual(['', 'The page loads slowly'])
})

test('the record hides every text it is handed, task ids used as words included', () => {
  const said = `password=${FAKE}`
  const journal = run([
    { kind: 'prompted', goal: said, request: said, isCommand: false },
    { kind: 'planned', items: [{ title: said, status: said }], isTodoList: false },
    { kind: 'taskAdded', id: said, title: said },
    { kind: 'taskChanged', id: said, title: said, status: 'in_progress' },
    { kind: 'actionStarted', id: 'a', shape: 'run', label: said, place: said, attempt: said },
    { kind: 'helperStarted', helperId: 'h1', callId: 'gone', parentId: '', name: said },
    { kind: 'helperCalled', helperId: 'h2' },
    { kind: 'helperNamed', helperId: 'h2', name: said },
    { kind: 'asked', question: said },
    { kind: 'waited', on: said },
    { kind: 'said', intention: said, learned: said },
    labels(1, { adds: said, moves: [{ label: said, stepIds: [said] }], shortSteps: [{ stepId: 'plan:1', short: said }], doing: said, learned: said }),
  ])
  const ended = run([{ kind: 'turnEnded', isAnswered: true, isStopped: false, question: said }], journal)
  expect(JSON.stringify([journal, ended])).not.toContain(FAKE)
  expect(journal.steps.map(step => step.id)).toContain(`task:password=${HIDDEN}`)
  expect(journal.actions.map(action => action.id)).toEqual(['a', 'helper:h1', 'helper:h2'])
})

test('two tasks with generated ids stay two tasks, and labels reach each of them', () => {
  const [one, two] = ['1', '2'].map(digit => `${digit}b9d6bcd-bbfd-4b2d-9b5d-ab8dfbbd4bed`) as [string, string]
  const journal = run([
    { kind: 'taskAdded', id: one, title: 'Build it' },
    { kind: 'taskAdded', id: two, title: 'Test it' },
    task(two, 'in_progress'),
    labels(0, { shortSteps: [{ stepId: `task:${one}`, short: 'Build' }], moves: [{ label: 'All', stepIds: [`task:${one}`] }], askedInStepId: `task:${two}`, doing: 'Testing', learnedStepId: `task:${two}`, learned: 'It loads slowly' }),
  ])
  expect(journal.steps.map(step => [step.title, step.status, step.short, step.learned])).toEqual([['Build it', 'pending', 'Build', ''], ['Test it', 'in_progress', '', 'It loads slowly']])
  expect([journal.doing, journal.moves[0]?.stepIds]).toEqual(['Testing', [journal.steps[0]?.id]])
})

test('runtime ids that look generated are kept, so calls and helpers still match', () => {
  const [callId, helperId, childId] = ['a1', 'b2', 'c3'].map(pair => `toolu_${pair.repeat(16)}`) as [string, string, string]
  const journal = run([
    asked('Rebuild the checkout page today'),
    started(callId),
    labels(1, { batch: [callId], title: 'Learn the page' }),
    spawned(helperId, callId),
    { kind: 'helperStarted', helperId: childId, callId: 'none', parentId: helperId, name: '' },
    ended(callId),
  ])
  expect(steps(journal)).toEqual(['in_progress Learn the page'])
  expect(journal.actions.map(action => [action.id, action.outcome, action.helpers.map(helper => helper.id)])).toEqual([[callId, 'running', [helperId, childId]]])
})

test('the mark of an attempt is made from the request with its secrets hidden', () => {
  const marks = (value: string): string[] =>
    [{ tool: 'Bash', command: `export API_TOKEN=${value}` }, { tool: 'mcp__made_up__login', password: value }, { tool: 'mcp__made_up__send', headers: { Authorization: `Bearer ${value}` } }].map(attemptOf)
  expect(marks(FAKE)).toEqual(marks('FAKE-another-value-1111'))
  expect(attemptOf({ tool: 'Bash', command: 'npm test' })).not.toBe(attemptOf({ tool: 'Bash', command: 'npm run build' }))
})

test('two requests of one length that differ inside the part that is read keep different marks', () => {
  for (const line of ['echo ok\n', 'x', '{"a":1},']) {
    const whole = line.repeat(Math.ceil(30_000 / line.length))
    const marks = [7_000, 8_000, 11_000].map(at => `${whole.slice(0, at)}y${whole.slice(at + 1)}`).flatMap(command => [
      attemptOf({ tool: 'Bash', command }),
      attemptOf({ tool: 'mcp__made_up__save', rows: [{ command }] }),
      attemptOf({ tool: 'mcp__made_up__save', rows: command.match(/[^]{1,500}/g) }),
    ])
    expect(new Set(marks).size).toBe(marks.length)
  }
})

test('a secret anywhere in a long request never changes its mark', () => {
  const line = 'echo ok and carry on\n'
  const forms = [(value: string) => `export API_TOKEN=${value}`, (value: string) => `curl -H "Authorization: Bearer ${value}"`, (value: string) => `git clone https://me:${value}@example.com/a.git`, (value: string) => `password: "${value}"`]
  for (const form of forms)
    for (const from of [7_000, 7_950, 7_970, 7_985, 7_999, 15_900, 15_950, 15_970, 15_980, 15_999]) {
      const mark = (value: string): string => attemptOf({ tool: 'Bash', command: `${line.repeat(800).slice(0, from)}\n${form(value)}\n${line.repeat(500)}` })
      expect(mark(FAKE)).toBe(mark('FAKE-another-one-11111'))
    }
})

test('the length of a secret never changes the mark of a request past the read limit', () => {
  const line = 'echo ok and carry on\n'
  const secrets = [10, 60, 900, 3200, 12_000].map(size => 'a1B2'.repeat(size / 2).slice(0, size))
  const request = (at: number, secret: string): string => `${line.repeat(800).slice(0, at)}\nexport API_TOKEN=${secret}\n${line.repeat(2000)}`
  const shapes: ((words: string) => Record<string, unknown>)[] = [
    words => ({ command: words }),
    words => ({ rows: words.split(/(?<=\n)/) }),
    words => ({ file_path: '/repo/a.ts', content: words }),
    words => ({ one: words, two: line.repeat(2000) + line.repeat(200) }),
    words => ({ rows: [line.repeat(1000), words] }),
  ]
  for (const shape of shapes)
    for (const at of [0, 7_990, 14_990, 15_990, 16_800]) {
      const marks = secrets.map(secret => attemptOf({ tool: 'mcp__made_up__save', ...shape(request(at, secret)) }))
      expect([shape(''), at, new Set(marks).size]).toEqual([shape(''), at, 1])
    }
})

test('a secret far below its opening sign never changes the mark', () => {
  const line = 'echo ok and carry on\n'
  const forms = [
    (value: string) => `${'-'.repeat(5)}BEGIN PRIVATE KEY${'-'.repeat(5)}\n${`abcd ${value}\n`.repeat(500)}`,
    (value: string) => `export API_TOKEN="${line.repeat(300)}${value}\n${line.repeat(300)}"`,
    (value: string) => `export API_TOKEN="${line.repeat(500)}${value}\n${line.repeat(500)}"`,
  ]
  for (const form of forms) expect(attemptOf({ tool: 'Bash', command: form(FAKE) })).toBe(attemptOf({ tool: 'Bash', command: form('FAKE-another-one-11111') }))
})

test('a request of any size is marked quickly', () => {
  for (const rows of [Array(8000).fill('--token '.repeat(30)), Array(300_000).fill(''), ['const value = compute(a, b)\n'.repeat(40_000)]]) {
    const startedAt = Date.now()
    attemptOf({ tool: 'mcp__made_up__save', rows })
    expect({ rows: rows.length, isQuick: Date.now() - startedAt < 1000 }).toEqual({ rows: rows.length, isQuick: true })
  }
})

test('a short field beside a huge one still tells two requests apart, in any order', () => {
  const content = 'echo ok\n'.repeat(5000)
  const mark = (path: string): string => attemptOf({ tool: 'mcp__made_up__save', content, path })
  expect(mark('/repo/a.ts')).not.toBe(mark('/repo/b.ts'))
  expect(attemptOf({ tool: 'mcp__made_up__save', path: '/repo/a.ts', content })).toBe(mark('/repo/a.ts'))
})

test('secrets of other lengths in two fields leave the mark as it was', () => {
  const mark = (one: string, two: string): string => attemptOf({ tool: 'mcp__made_up__save', one: `password=${one}`, two: `password=${two}` })
  const [short, long] = ['FAKE-11111', 'FAKE-another-one-11111']
  expect(mark(short, long)).toBe(mark(long, short))
})

test('two long fields of one size give one mark in either order', () => {
  const [one, two] = ['one\n', 'two\n'].map(line => line.repeat(2500)) as [string, string]
  expect(attemptOf({ tool: 'mcp__made_up__save', one, two })).toBe(attemptOf({ tool: 'mcp__made_up__save', two, one }))
})

test('two long requests of different lengths keep different marks when they differ inside the part that is read', () => {
  for (const opening of ['echo ok\n'.repeat(1200), 'x'.repeat(9000)]) {
    expect(attemptOf({ tool: 'Bash', command: `${opening}npm test` })).not.toBe(attemptOf({ tool: 'Bash', command: `${opening}npm run build` }))
    expect(attemptOf({ tool: 'mcp__made_up__save', rows: [opening, 'one'] })).not.toBe(attemptOf({ tool: 'mcp__made_up__save', rows: [opening, 'three'] }))
  }
})

test('a task that ended out of sight hands the mark back to the plan step it interrupted', () => {
  const interrupted = run([planned('completed', 'in_progress'), { kind: 'taskAdded', id: '1', title: 'Fix it' }, { ...task('1', 'in_progress'), isHelper: false } as JournalEvent])
  for (const tasks of [[], [{ id: '1', title: 'Fix it', status: 'completed' }]]) {
    const found = run([{ kind: 'tasksFound', tasks }], interrupted)
    expect(planIn(found).find(step => step.title === 'Step B')?.status).toBe('in_progress')
  }
})
