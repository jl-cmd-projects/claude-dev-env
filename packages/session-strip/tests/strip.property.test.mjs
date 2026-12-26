import { test } from 'node:test'
import assert from 'node:assert/strict'
import fc from 'fast-check'
import { closingQuestion } from '../hooks/plain.ts'
import { closingRead } from '../hooks/redact.ts'
import { BOTTOM_ACTIONS, EMPTY, HEADLINES, bottomAction, carried, clean, isFromPerson, questionAsked, isAllDone, questionIn, reduce, rowsWanted, view, waitingOn } from '../hooks/strip.ts'
import { movesOf } from '../hooks/moves.ts'
import { planOf, stepsOf } from '../hooks/view.ts'
import { planChange } from '../hooks/calls.ts'
import { record } from '../hooks/journal.ts'
import { EMPTY_JOURNAL, isTask, planIn } from '../hooks/steps.ts'

const RUNS = { numRuns: 3000 }
const REASONS = ['answer', 'aborted', 'refusal', 'error']

const word = fc.constantFrom('Build', 'Test', 'Ship', 'it', '?', '*', '`', '\n', '  ', 'x'.repeat(90))
const text = fc.oneof(fc.array(word, { maxLength: 6 }).map(parts => parts.join(' ')), fc.string({ maxLength: 200 }))
const status = fc.oneof(fc.constantFrom('pending', 'in_progress', 'completed'), fc.constantFrom('deleted', '', 'nonsense', '__proto__', 'constructor'))
const id = fc.oneof(fc.constantFrom('1', '2', '3'), fc.string({ maxLength: 3 }))
const position = fc.integer({ min: -2, max: 8 })
const items = fc.array(fc.record({ title: text, status }), { maxLength: 8 })
const event = fc.oneof(
  fc.record({ kind: fc.constant('planned'), items, isTodoList: fc.boolean() }),
  fc.record({ kind: fc.constant('moved'), isAdvance: fc.boolean(), done: fc.array(position, { maxLength: 3 }), start: position }),
  fc.record({ kind: fc.constant('taskAdded'), id, title: text }),
  fc.record({ kind: fc.constant('taskChanged'), id, title: text, status, isHelper: fc.boolean() }),
  fc.record({ kind: fc.constant('tasksFound'), tasks: fc.array(fc.record({ id, title: text, status }), { maxLength: 4 }) }),
  fc.record({ kind: fc.constant('actionStarted'), id, shape: fc.constant('run'), label: text, place: text, attempt: id }),
  fc.record({ kind: fc.constant('asked'), question: text }),
  fc.record({ kind: fc.constant('answered') }),
  fc.record({ kind: fc.constant('replied') }),
  fc.record({ kind: fc.constant('finished'), answer: text, reason: fc.constantFrom(...REASONS) }),
  fc.record({ kind: fc.constant('started') }),
  fc.record({ kind: fc.constant('waiting'), count: fc.integer({ min: 0, max: 3 }) }),
  fc.record({ kind: fc.constant('heldUp'), waitingFor: text }),
  fc.record({ kind: fc.constant('failing'), stuckOn: text }),
  fc.record({ kind: fc.constant('judged'), outcome: fc.constantFrom('left', 'unknown', 'done') }),
)
const history = fc.array(event, { maxLength: 25 })
const ON_PLAN = new Set(['planned', 'moved', 'taskAdded', 'taskChanged', 'tasksFound'])
const FRESH = { strip: EMPTY, journal: EMPTY_JOURNAL }
const TICKED = { kind: 'moved', isAdvance: true, done: [], start: 0 }

function next({ strip, journal }, event) {
  if (event.kind === 'actionStarted') return { strip, journal: record(journal, event) }
  if (ON_PLAN.has(event.kind)) {
    const planned = record(journal, event)
    return { strip: reduce(strip, { kind: 'listed', items: planIn(planned) }), journal: planned }
  }
  const moved = reduce(strip, event)
  return { strip: moved, journal: event.kind === 'judged' && isAllDone(moved) ? record(journal, TICKED) : journal }
}

const needsPerson = state => state.ask !== '' || Boolean(state.waitingFor)
const both = events => events.reduce(next, FRESH)
const after = events => both(events).strip
const screen = fc.tuple(history, fc.boolean(), fc.integer({ min: 2, max: 30 }))

const holds = (name, arbitrary, check) => test(name, () => fc.assert(fc.property(arbitrary, check), RUNS))

holds('nothing is ever shown twice', screen, ([events, isWorking, maxRows]) => {
  const texts = view(after(events), isWorking, maxRows).map(line => line.text)
  assert.equal(new Set(texts).size, texts.length)
})

holds('exactly one headline, first, and it matches the state', screen, ([events, isWorking, maxRows]) => {
  const state = after(events)
  const lines = view(state, isWorking, maxRows)
  assert.equal(lines.filter(line => line.tone === 'headline').length, 1)
  const isStuck = isWorking && !needsPerson(state) && Boolean(state.stuckOn)
  const isDone = !needsPerson(state) && !isWorking && state.waits === 0 && state.outcome === 'done' && state.steps.every(step => !step.content || step.status === 'completed')
  assert.equal(lines[0].text.startsWith('⚠️ Stuck on: '), isStuck)
  assert.ok(isStuck || Object.values(HEADLINES).includes(lines[0].text))
  assert.equal(lines[0].text === HEADLINES.needs, needsPerson(state))
  assert.equal(lines[0].text === HEADLINES.done, isDone)
})

holds('every line is one short line and the strip fits its rows', screen, ([events, isWorking, maxRows]) => {
  const lines = view(after(events), isWorking, maxRows)
  assert.ok(lines.length <= maxRows)
  for (const line of lines) {
    assert.ok(line.text.trim().length > 0)
    assert.ok(!/[\n\r]/.test(line.text))
    assert.ok([...line.text].length <= 102)
  }
})

const action = fc.option(fc.constantFrom(...Object.values(BOTTOM_ACTIONS)), { nil: null })
const extras = fc.record({ columns: fc.integer({ min: 1, max: 120 }), action, told: fc.oneof(fc.constant(''), text, fc.constant('a reason\n'.repeat(200))) })

holds('the strip never draws more rows than it has, whatever Archive answers', fc.tuple(screen, fc.integer({ min: 0, max: 12 }), extras), ([[events, isWorking], maxRows, extra]) => {
  const lines = view(after(events), isWorking, maxRows, extra)
  assert.ok(lines.every(line => Number.isInteger(line.rows) && line.rows >= 1))
  assert.ok(lines.reduce((sum, line) => sum + line.rows, 0) <= maxRows)
  if (extra.told && maxRows >= 3) assert.ok(lines.some(line => line.tone === 'told'))
})

function asciiWrappedLines(line, columns) {
  const out = ['']
  for (const word of line.split(' ')) {
    const cur = out[out.length - 1]
    if (!cur && word.length <= columns) out[out.length - 1] = word
    else if (cur && cur.length + 1 + word.length <= columns) out[out.length - 1] = `${cur} ${word}`
    else {
      if (cur) out.push('')
      for (let at = 0; at < word.length; at += columns) {
        if (at > 0) out.push('')
        out[out.length - 1] = word.slice(at, at + columns)
      }
    }
  }
  return out
}

const askWord = fc.constantFrom('Should', 'we', 'migrate', 'configuration', 'authentication', 'architecture', 'middleware', 'PostgreSQL', 'deployment', 'before', 'shipping', 'now', 'supercalifragilisticexpialidociouslongidentifier')
const wrappedQuestion = fc.array(askWord, { minLength: 3, maxLength: 10 }).map(parts => `${parts.join(' ')}?`)

holds('a wrapped question is never cut at 35 to 55 columns when rows are available', fc.tuple(wrappedQuestion, fc.integer({ min: 35, max: 55 })), ([question, columns]) => {
  const steps = [1, 2, 3, 4, 5].map(n => ({ id: `plan:${n}`, content: `Step ${n}`, status: n === 1 ? 'in_progress' : 'pending' }))
  const state = { ...EMPTY, steps, ask: clean(question) }
  const needed = asciiWrappedLines(`→ ${state.ask}`, columns).length
  const maxRows = needed + 4
  const lines = view(state, false, maxRows, { columns, action: null, told: '' })
  const askLine = lines.find(line => line.tone === 'ask')
  assert.ok(askLine)
  assert.ok(askLine.rows >= needed, `got ${askLine.rows} rows, need ${needed} at ${columns} cols for ${JSON.stringify(askLine.text)}`)
  assert.ok(lines.reduce((sum, line) => sum + line.rows, 0) <= maxRows)
})

test('word-wrapped, wide-character, astral-CJK, and unbroken-word questions keep all rows at 35 to 55 columns', () => {
  const cases = [
    ['Which configuration authentication architecture middleware?', 35, 3],
    ['Should we migrate configuration authentication architecture middleware before deployment now?', 45, 3],
    ['続けても大丈夫でしょうか？設定ファイルを確認してこのまま進めますか？', 35, 3],
    [`${'𠀀'.repeat(35)}?`, 35, 3],
    [`${'⚙️ '.repeat(14)}continue?`, 35, 2],
    ['Use https://example.com/very-long-unbroken-configuration-endpoint-path now?', 40, 3],
  ]
  const steps = [1, 2, 3, 4].map(n => ({ id: `plan:${n}`, content: `Step ${n}`, status: n === 1 ? 'in_progress' : 'pending' }))
  for (const [question, columns, expectedRows] of cases) {
    const state = { ...EMPTY, steps, ask: clean(question) }
    const lines = view(state, false, expectedRows + 2, { columns, action: null, told: '' })
    const askLine = lines.find(line => line.tone === 'ask')
    assert.ok(askLine)
    assert.ok(askLine.rows >= expectedRows, `got ${askLine.rows} rows, need ${expectedRows} at ${columns} cols for ${question}`)
    assert.ok(lines.reduce((sum, line) => sum + line.rows, 0) <= expectedRows + 2)
  }
})

test('a single-row strip keeps the question without exceeding maxRows', () => {
  const state = reduce(EMPTY, { kind: 'asked', question: 'Ship it?' })
  const lines = view(state, false, 1, { columns: 40, action: null, told: '' })
  assert.equal(lines.length, 1)
  assert.equal(lines[0].tone, 'ask')
  assert.equal(lines[0].rows, 1)
  assert.equal(lines[0].text, '→ Ship it?')
})

test('a wrapped question takes priority over the last step row when rows are tight', () => {
  const state = {
    ...EMPTY,
    steps: [{ id: 'plan:1', content: 'Step 1', status: 'in_progress' }],
    ask: clean('Which configuration authentication architecture middleware?'),
  }
  const lines = view(state, false, 4, { columns: 35, action: null, told: '' })
  const askLine = lines.find(line => line.tone === 'ask')
  assert.ok(askLine)
  assert.equal(askLine.rows, 3)
  assert.equal(lines.reduce((sum, line) => sum + line.rows, 0), 4)
})

test('joined emoji count as one grapheme so a 3-row strip keeps the question on one row', () => {
  const state = {
    ...EMPTY,
    steps: [{ id: 'plan:1', content: 'Ship it', status: 'in_progress' }],
    ask: clean('👩‍💻 👩‍💻 👩‍💻 👩‍💻 👩‍💻 Can we ship today?'),
  }
  const lines = view(state, false, 3, { columns: 35, action: null, told: '' })
  const askLine = lines.find(line => line.tone === 'ask')
  assert.ok(askLine)
  assert.equal(rowsWanted(askLine, 35), 1)
  assert.equal(askLine.rows, 1)
  assert.ok(lines.reduce((sum, line) => sum + line.rows, 0) <= 3)
})

test('flag emoji count as two columns so wrapped flag questions get enough rows', () => {
  const steps = [1, 2, 3].map(n => ({ id: `plan:${n}`, content: `Step ${n}`, status: n === 1 ? 'in_progress' : 'pending' }))
  const state = { ...EMPTY, steps, ask: clean(`${'🇨🇦 '.repeat(10)}Continue?`) }
  const lines = view(state, false, 5, { columns: 35, action: null, told: '' })
  const askLine = lines.find(line => line.tone === 'ask')
  assert.ok(askLine)
  assert.ok(askLine.rows >= 2, `got ${askLine.rows} rows, need at least 2`)
  assert.ok(lines.reduce((sum, line) => sum + line.rows, 0) <= 5)
})

holds('a question is never hidden', screen, ([events, isWorking, maxRows]) => {
  const state = after(events)
  assert.equal(view(state, isWorking, maxRows).some(line => line.tone === 'ask'), needsPerson(state))
})

holds('while working, the move holding the current step is marked, and never when idle', fc.tuple(history, fc.boolean()), ([events, isWorking]) => {
  const { strip, journal } = both(events)
  const shownMoves = movesOf(journal, isWorking)
  const nowMoves = shownMoves.filter(move => move.mark === 'now')
  assert.ok(nowMoves.length <= 1)
  if (!isWorking) assert.equal(nowMoves.length, 0)
  const current = strip.steps.find(step => step.status === 'in_progress' && step.content !== '')
  if (isWorking && current && planOf(journal).some(step => step.id === current.id)) {
    assert.equal(nowMoves.length, 1)
    assert.ok(nowMoves[0].steps.some(step => step.id === current.id))
  }
})

test('a paused step returned to currentStepId stays marked as the current move', () => {
  const { strip, journal } = both([
    { kind: 'tasksFound', tasks: [{ id: '2', title: '', status: 'in_progress' }, { id: '1', title: 'Build', status: 'in_progress' }] },
    { kind: 'taskChanged', id: '2', title: 'Build', status: 'pending', isHelper: false },
  ])
  const current = strip.steps.find(step => step.status === 'in_progress' && step.content !== '')
  assert.equal(current?.id, 'task:1')
  const nowMoves = movesOf(journal, true).filter(move => move.mark === 'now')
  assert.equal(nowMoves.length, 1)
  assert.ok(nowMoves[0].steps.some(step => step.id === 'task:1'))
  assert.equal(movesOf(journal, false).filter(move => move.mark === 'now').length, 0)
})

test('a carried paused step resumed on a follow-up turn stays marked as the current move', () => {
  const { journal } = both([
    { kind: 'tasksFound', tasks: [{ id: '2', title: 'Check', status: 'in_progress' }, { id: '1', title: 'Build', status: 'in_progress' }] },
    { kind: 'replied', isFromPerson: true },
    { kind: 'taskChanged', id: '2', title: 'Check', status: 'pending', isHelper: false },
  ])
  const nowMoves = movesOf(journal, true).filter(move => move.mark === 'now')
  assert.equal(nowMoves.length, 1)
  assert.ok(nowMoves[0].steps.some(step => step.id === 'task:1'))
  assert.equal(movesOf(journal, false).filter(move => move.mark === 'now').length, 0)
})

holds('steps stay well formed after any history and any list', fc.tuple(history, items), ([events, listed]) => {
  const numbered = listed.map((item, index) => ({ ...item, id: `plan:${index}` }))
  for (const { steps } of [after(events), reduce(after(events), { kind: 'listed', items: numbered })]) wellFormed(steps)
})

function wellFormed(steps) {
  assert.equal(new Set(steps.map(step => step.id)).size, steps.length)
  assert.ok(steps.every(step => step.content === clean(step.content) && ['pending', 'in_progress', 'completed'].includes(step.status)))
  assert.ok(steps.filter(step => step.status === 'in_progress').length <= 1)
}

holds('a list sent whole shows only its own steps and the tasks', fc.tuple(history, items, fc.boolean()), ([events, listed, isTodoList]) => {
  const tasks = after(events).steps.filter(isTask).length
  assert.equal(after([...events, { kind: 'planned', items: listed, isTodoList }]).steps.length, listed.length + tasks)
})

holds('a question stays until the person replies or a new one replaces it', fc.tuple(history, event), ([events, last]) => {
  const before = after(events)
  const then = after([...events, last])
  const mayClear = last.kind === 'replied' || last.kind === 'answered'
  if (before.ask && !mayClear) assert.notEqual(then.ask, '')
})

holds('advancing never undoes finished work', history, events => {
  const before = after(events)
  const then = after([...events, TICKED])
  const finished = new Set(then.steps.filter(step => step.status === 'completed').map(step => step.id))
  assert.ok(before.steps.filter(step => step.status === 'completed').every(step => finished.has(step.id)))
})

holds('the same event twice changes nothing more', fc.tuple(history, event), ([events, last]) => {
  fc.pre(last.kind !== 'moved')
  const once = after([...events, last])
  assert.deepEqual(after([...events, last, last]), once)
})

test('a reply that ends in a question asks it, however it is wrapped', () => {
  for (const answer of ['Ship it?', '**Ship it?**', 'Done.\n\nShip it?\n\n', '_Ship it?_', '(Ship it?)', '"Ship it?"']) {
    assert.match(reduce(EMPTY, { kind: 'finished', answer }).ask, /Ship it\?/)
  }
})

holds('a turn that did not end normally is never called done', fc.tuple(history, fc.constantFrom('aborted', 'refusal', 'error'), text), ([events, reason, answer]) => {
  const state = reduce(after(events), { kind: 'finished', answer, reason })
  assert.notEqual(view(state, false, 20)[0].text, HEADLINES.done)
})

holds('every shown step is held by a move when a plan exists', history, events => {
  const { journal } = both(events)
  if (planOf(journal).length === 0) return
  const expected = stepsOf(journal).map(step => step.id)
  const held = movesOf(journal, true).flatMap(move => move.steps.map(step => step.id))
  assert.deepEqual(held, expected)
})

const anything = fc.anything({ maxDepth: 3 })
const toolName = fc.oneof(fc.constantFrom('mcp__ccd_turn__update_plan', 'TodoWrite', 'TaskCreate', 'TaskUpdate', 'TaskList', 'AskUserQuestion', 'Bash'), anything)
const call = fc.record(
  { tool: toolName, items: anything, todos: anything, done: anything, start: anything, advance: anything, taskId: anything, subject: anything, status: anything, questions: anything },
  { requiredKeys: ['tool'] },
)

holds('no tool call, however malformed, can break the strip', fc.tuple(history, call, anything), ([events, raw, result]) => {
  const change = planChange(raw, { result })
  const state = after(change ? [...events, change] : events)
  const question = questionAsked(raw)
  view(question ? reduce(state, { kind: 'asked', question }) : state, true, 10)
})

holds("a helper agent's tool calls never touch the strip, except the tasks it makes and moves", fc.tuple(call, anything, fc.string()), ([raw, result, agentId]) => {
  if (raw.tool !== 'TaskCreate' && raw.tool !== 'TaskUpdate') assert.equal(planChange({ ...raw, agentId }, { result }), null)
  assert.equal(questionAsked({ ...raw, agentId }), '')
})

test('only a person replying can clear a question', () => {
  for (const kind of ['composer', 'bridge', 'sdk', undefined]) assert.equal(isFromPerson(kind), true)
  for (const kind of ['task-notification', 'scheduled-trigger', 'peer', 'peer-send-message']) assert.equal(isFromPerson(kind), false)
})

test('a question near the end of a reply is never reported as done', () => {
  for (const answer of [
    'Should I deploy? Tell me yes or no.',
    'Should I deploy?\n\n- yes\n- no',
    'Ship it? 🚀',
    'Want me to ship it (or wait?).',
    '続けますか？',
  ]) {
    const state = reduce(EMPTY, { kind: 'finished', answer, reason: 'answer' })
    assert.equal(view(state, false, 8)[0].text, HEADLINES.needs, answer)
  }
  for (const answer of ['See https://example.com/a?b=1 for it.', '```\nx ? y : z\n```\nShipped.']) {
    assert.equal(questionIn(answer), '', answer)
  }
})

test('done needs every step finished, but for the plan step the agent ended on', () => {
  fc.assert(
    fc.property(fc.array(fc.constantFrom('pending', 'in_progress', 'completed'), { minLength: 1 }), fc.constantFrom('plan', 'todo', 'task'), (statuses, source) => {
      const state = reduce(EMPTY, { kind: 'listed', items: statuses.map((status, index) => ({ id: `${source}:${index}`, title: `step ${index}`, status })) })
      const ended = [{ kind: 'finished', answer: 'Merged.', reason: 'answer' }, { kind: 'judged', outcome: 'done' }].reduce(reduce, state)
      const isDone = view(ended, false, 40)[0].text === HEADLINES.done
      const rest = statuses.filter(status => status !== 'completed')
      assert.equal(isDone, rest.length === 0 || (source === 'plan' && rest.length === 1 && rest[0] === 'in_progress'))
    }),
    { numRuns: 3000 },
  )
})

test('a same-named unfinished step is never hidden behind a finished one', () => {
  const state = reduce(EMPTY, { kind: 'listed', items: [{ id: 'plan:1', title: 'A', status: 'completed' }, { id: 'plan:2', title: 'A', status: 'pending' }] })
  assert.deepEqual(view(state, false, 8).map(line => line.text), [HEADLINES.left])
})

holds('a step ticked off when the turn reads done stays ticked when the plan changes', fc.tuple(history, id, text), ([events, taskId, title]) => {
  const closed = both([...events, { kind: 'finished', answer: 'Merged.', reason: 'answer' }, { kind: 'judged', outcome: 'done' }])
  fc.pre(isAllDone(closed.strip))
  fc.pre(!closed.journal.steps.some(step => step.id === `task:${taskId}`))
  const { strip } = next(closed, { kind: 'taskAdded', id: taskId, title })
  assert.ok(strip.steps.slice(0, closed.strip.steps.length).every(step => !step.content || step.status === 'completed'))
})

test('advancing skips a deleted step', () => {
  const state = after([{ kind: 'planned', items: [{ title: 'A', status: 'deleted' }, { title: 'B', status: 'pending' }], isTodoList: false }, TICKED])
  assert.equal(state.steps[1].status, 'in_progress')
})

const ended = { kind: 'finished', answer: 'All merged.', reason: 'answer' }
const headline = events => view(after(events), false, 8)[0].text

test('a verdict that lands after a new turn began is dropped', () => {
  assert.equal(headline([ended, { kind: 'started' }, { kind: 'judged', outcome: 'done' }]), HEADLINES.none)
})

const stopped = stop => [{ kind: 'waiting', count: 1, on: waitingOn(stop) }, ended]

test('the waiting line names each task by its description, else its type in plain words', () => {
  const background_tasks = [{ description: 'Run the tests', command: 'npm test', type: 'shell' }, { command: 'make build', type: 'shell' }]
  assert.equal(headline(stopped({ background_tasks })), '⏳ Waiting on: Run the tests · a command')
  assert.equal(headline(stopped({ background_tasks: [{ type: 'subagent' }, { type: 'something new' }] })), '⏳ Waiting on: a helper · a background task')
})

test('a description that repeats its command, or marks a secret in one of these ways, gives way to the task type', () => {
  const canary = 'Zq7canary'
  const held = [
    `export API_TOKEN=${canary}`,
    `curl -u admin:${canary} host`,
    `mysql -p${canary} main`,
    `clone https://bob:${canary}@host/repo`,
    `send Authorization: Bearer ${canary}`,
    `use ghp_${canary}abcdefghijklmnop`,
    `${'word '.repeat(10)}password ${canary}`,
    `fetch 9f8e7d6c5b4a39281706f5e4d3c2b1a0`,
    `unlock with pin ${canary}`,
    `log in, pass ${canary}`,
    `send X-Auth: ${canary}`,
    `open with DB_PASS ${canary}`,
    `set USER_PIN: ${canary}`,
    `tok\u200ben ${canary}`,
    `pass\u0000word ${canary}`,
    `se\u001b[31mcret ${canary}`,
    `coo\ufeffkie ${canary}`,
    `${'\u200b'.repeat(500)}password ${canary}`,
    `deploy ${canary} ${'then wait '.repeat(50)}password`,
    `passwd ${canary}`,
    `passphrase ${canary}`,
    `passcode ${canary}`,
    `pwd ${canary}`,
    `credential ${canary}`,
    `bearer ${canary}`,
    `authorization ${canary}`,
    `private key ${canary}`,
    `API key ${canary}`,
    `access_key ${canary}`,
    `open ftp://${canary}@host`,
    `open ftp://bob:${canary}`,
    `tool -p${canary}`,
    `tool --user ${canary}`,
    `sshpass -p ${canary}`,
    `use sk-${canary}-x`,
    `set level=${canary}`,
    `auth: ask ${canary}`,
    `fetch ${canary}andmoreletters`,
    `mysql -p with ${canary}`,
    `use sk_${canary}`,
  ]
  for (const description of held) {
    assert.equal(waitingOn({ background_tasks: [{ description, type: 'shell' }] }), 'a command', description)
    assert.equal(view({ ...EMPTY, waits: 1, waitingOn: description, outcome: 'done' }, false, 8)[0].text, HEADLINES.waiting, description)
  }
  assert.equal(waitingOn({ background_tasks: [{ description: `deploy ${canary}`, command: `deploy ${canary}`, type: 'shell' }] }), 'a command')
  assert.equal(waitingOn({ background_tasks: [{ description: `deploy ${canary}`, command: `cd app && deploy ${canary} --now`, type: 'shell' }] }), 'a command')
  assert.equal(waitingOn({ background_tasks: [{ description: `Run deploy ${canary} again`, command: `deploy ${canary}\n`, type: 'shell' }] }), 'a command')
  assert.equal(waitingOn({ background_tasks: [{ description: `deploy  ${canary} now`, command: `cd app\ndeploy\t${canary}\n  now`, type: 'shell' }] }), 'a command')
  assert.equal(waitingOn({ background_tasks: [{ description: `Run deploy ${canary} again`, command: `deploy \n ${canary}`, type: 'shell' }] }), 'a command')
  const long = `deploy ${canary} ${'--with more '.repeat(40)}`
  assert.equal(waitingOn({ background_tasks: [{ description: `Run ${long}`, command: long, type: 'shell' }] }), 'a command')
  assert.equal(waitingOn({ background_tasks: [{ description: `Deploy ${canary}`, command: `deploy ${canary}`, type: 'shell' }] }), 'a command')
  assert.equal(waitingOn({ background_tasks: [{ description: `run deploy ${canary}`, command: `DEPLOY ${canary}`, type: 'shell' }] }), 'a command')
  assert.equal(waitingOn({ background_tasks: [{ command: canary, type: canary }] }), 'a background task')
})

test('plain descriptions keep their words', () => {
  const plain = ['Watch the review checks', 'Run pytest in tests/', 'Build the passing-state page', 'Run the tests', 'Rebuild Zanzibar invoices', 'List the author names', 'Pinpoint the slow page']
  for (const description of plain) {
    assert.equal(waitingOn({ background_tasks: [{ description, command: 'node --test tests/zebra.test.mjs', type: 'shell' }] }), description)
  }
})

test('a one-word command hides only a description that says nothing more', () => {
  const named = (description, command) => waitingOn({ background_tasks: [{ description, command, type: 'shell' }] })
  for (const [description, command] of [['Make the build', 'make'], ['Run pytest', 'pytest\n'], ['List the tools', 'ls'], ['Start docker-compose', 'docker-compose']]) {
    assert.equal(named(description, command), description)
  }
  for (const [description, command] of [['make', 'make'], ['Make.', 'make'], ['`make`', 'make'], ['$ make build', 'make build'], ['build', 'make build'], ['Run make build now', 'make build'], ['Run ./deploy>log now', './deploy>log']]) {
    assert.equal(named(description, command), 'a command', description)
  }
})

test('codes and unseen characters in a name are left out of the row', () => {
  const said = '\u001b[1mRun\u001b[0m the\n\u202etests\u0007'
  assert.equal(headline(stopped({ background_tasks: [{ description: said }] })), '⏳ Waiting on: Run the tests')
  assert.equal(view({ ...EMPTY, waits: 1, waitingOn: said, outcome: 'done' }, false, 8)[0].text, '⏳ Waiting on: Run the tests')
})

test('a terminal title with no end is left out of the row', () => {
  for (const said of ['Run the tests\u001b]0;build', 'Run the tests\u009d0;build', '\u001b]0;build\u001b[0mRun the tests']) {
    assert.equal(headline(stopped({ background_tasks: [{ description: said }] })), '⏳ Waiting on: Run the tests')
    assert.equal(view({ ...EMPTY, waits: 1, waitingOn: said, outcome: 'done' }, false, 8)[0].text, '⏳ Waiting on: Run the tests')
  }
  assert.equal(waitingOn({ background_tasks: [{ description: '\u001b]0;build', type: 'shell' }] }), 'a command')
})

test('charset codes and device strings are left out of the row', () => {
  const held = [
    '\u001b(BRun\u001b)0 the\u001b$(C tests',
    '\u001bP1$r0m\u001b\\Run the tests',
    '\u0090q#0\u009cRun the tests',
    'Run the tests\u001bPq#0',
    'Run the \u001bPtmux;\u001b\u001b]0;build\u0007\u001b\\tests',
    'Run the \u001bPtmux;\u001b\u001b[31mwrapped\u001b\\tests',
    'Run the \u0090tmux;\u001b\u001b[31mwrapped\u001b\u001b[0m\u009ctests',
    'Run the tests\u001bPtmux;\u001b\u001b[31mwrapped',
  ]
  for (const said of held) {
    assert.equal(headline(stopped({ background_tasks: [{ description: said }] })), '⏳ Waiting on: Run the tests', JSON.stringify(said))
    assert.equal(view({ ...EMPTY, waits: 1, waitingOn: said, outcome: 'done' }, false, 8)[0].text, '⏳ Waiting on: Run the tests', JSON.stringify(said))
  }
})

test('a secret word split by a code, or partly taken by one, still hides the name', () => {
  const held = [
    'pass\u001b(Bword Zq7canary',
    'to\u001bPq#0\u001b\\ken Zq7canary',
    'to\u0090q#0\u009cken Zq7canary',
    '\u001b(password Zq7canary',
    '\u001b[password Zq7canary',
    '\u001bPpassword\u001b\\ Zq7canary',
    '\u001b(to\u001b[1mken Zq7canary',
    '\u001bPto\u001b[1mken Zq7canary',
    'to\u001bPtmux;\u001b\u001b[1mken\u001b\\ Zq7canary',
    'pass\u001bPtmux;\u001b\u001b[1mx\u001b\\word Zq7canary',
  ]
  for (const said of held) {
    assert.equal(waitingOn({ background_tasks: [{ description: said, type: 'shell' }] }), 'a command', JSON.stringify(said))
    assert.equal(view({ ...EMPTY, waits: 1, waitingOn: said, outcome: 'done' }, false, 8)[0].text, HEADLINES.waiting, JSON.stringify(said))
  }
})

test('a device string does not hide that a description repeats its command', () => {
  const pairs = [
    ['Deploy Zq7canary', '\u001bPq\ndeploy Zq7canary'],
    ['Deploy Zq7canary', '\u0090q\ndeploy Zq7canary'],
    ['Deploy \u001b[1mZq7canary', '\u001bPq\ndeploy Zq7canary'],
    ['Deploy \u001bPq\u001b\\Zq7canary', 'deploy \u001bPq\u001b\\Zq7canary'],
    ['Deploy (Zq7canary', 'deploy \u001b(Zq7\u001b[1mcanary'],
    ['Deploy \u001bPtmux;\u001b\u001b[31mwrapped\u001b\\Zq7canary', 'deploy Zq7canary'],
  ]
  for (const [description, command] of pairs) {
    assert.equal(waitingOn({ background_tasks: [{ description, command, type: 'shell' }] }), 'a command', JSON.stringify(command))
  }
})

test('a title escape in a command does not drop the words after it', () => {
  for (const start of ['\u001b]', '\u009d']) {
    const command = `${start}0;t\ndeploy Zq7canary`
    assert.equal(waitingOn({ background_tasks: [{ description: 'Deploy Zq7canary', command, type: 'shell' }] }), 'a command')
  }
})

test('a type that is no task type is a background task', () => {
  for (const type of ['__proto__', 'constructor', 'toString']) assert.equal(waitingOn({ background_tasks: [{ type }] }), 'a background task', type)
})

test('safe names stay on the line when a cut or a neighbour makes them look like a secret', () => {
  const row = (...descriptions) => headline(stopped({ background_tasks: descriptions.map(description => ({ description })) }))
  assert.equal(row('Check the doc and then ask the author'), '⏳ Waiting on: Check the doc and then ask the aut…')
  assert.equal(row('Look at the page: http://localhost:8080'), '⏳ Waiting on: Look at the page: http://localhost…')
  assert.equal(row('Restart mysql', 'Forward -p 80'), '⏳ Waiting on: Restart mysql · Forward -p 80')
  assert.equal(row('Solve for x =', 'Two', 'Three'), '⏳ Waiting on: Solve for x = · Two +1 more')
  assert.equal(row('Solve for x =', 'Solve for x ='), '⏳ Waiting on: Solve for x = +1 more')
})

test('a saved name that looks secret is never drawn, wherever it stands', () => {
  for (const waitingOn of ['password Zq7canary', 'One · password Zq7canary', 'password Zq7canary · One +2 more', 'mysql -h db -p Zq7canary · One']) {
    assert.equal(view({ ...EMPTY, waits: 2, waitingOn, outcome: 'done' }, false, 8)[0].text, HEADLINES.waiting, waitingOn)
  }
})

test('a new turn drops the saved name', () => {
  assert.equal(after([...stopped({ background_tasks: [{ description: 'Run the tests' }] }), { kind: 'started' }]).waitingOn, '')
})

test('tasks sharing a name are each still counted', () => {
  const shell = { type: 'shell' }
  assert.equal(waitingOn({ background_tasks: [shell, shell, shell] }), 'a command +2 more')
  assert.equal(waitingOn({ background_tasks: [shell, shell, { type: 'subagent' }] }), 'a command · a helper +1 more')
  assert.equal(waitingOn({ session_crons: [{}, {}] }), 'a scheduled check +1 more')
})

test('past two names the rest are counted, and a cron is a scheduled check', () => {
  const background_tasks = [{ description: 'One' }, { description: 'Two' }, { description: 'Three' }]
  assert.equal(headline(stopped({ background_tasks, session_crons: [{ prompt: 'look again' }] })), '⏳ Waiting on: One · Two +2 more')
  assert.equal(headline(stopped({ session_crons: [{ prompt: 'look again' }] })), '⏳ Waiting on: a scheduled check')
})

test('with nothing to name, or in state saved before names, the waiting line still says what is waited on', () => {
  assert.equal(headline(stopped({ background_tasks: [{}] })), '⏳ Waiting on: a background task')
  assert.equal(view({ ...EMPTY, waits: 1, outcome: 'done' }, false, 8)[0].text, '⏳ Waiting on: a background task')
})

holds('a waiting line stays one short line whatever the tasks are', fc.anything({ maxDepth: 3 }), anythingListed => {
  const long = { description: 'x'.repeat(300) }
  for (const background_tasks of [anythingListed, [long, { command: 'y'.repeat(300) }, anythingListed]]) {
    const text = headline(stopped({ background_tasks }))
    assert.ok([...text].length <= 102 && !/[\n\r]/.test(text))
  }
})

const canaryValue = 'Zq7canary'
const carrying = fc.constantFrom(
  `log in with password=${canaryValue}`,
  `export API_TOKEN=${canaryValue}`,
  `send Authorization: Bearer ${canaryValue}`,
  `open ftp://bob:${canaryValue}@host/a`,
  `the password is ${canaryValue}. Ship it?`,
  `Is the password fake-${canaryValue} right?`,
  `password: |\n  ${canaryValue}?`,
  `${'word '.repeat(19)}password=${canaryValue}`,
)
const secretEvent = fc.oneof(
  event.filter(made => made.kind !== 'waiting'),
  fc.record({ kind: fc.constant('planned'), items: fc.array(fc.record({ title: carrying, status }), { maxLength: 4 }), isTodoList: fc.boolean() }),
  fc.record({ kind: fc.constant('tasksFound'), tasks: fc.array(fc.record({ id, title: carrying, status }), { maxLength: 4 }) }),
  fc.record({ kind: fc.constant('taskAdded'), id, title: carrying }),
  fc.record({ kind: fc.constant('taskChanged'), id, title: carrying, status }),
  fc.record({ kind: fc.constant('asked'), question: carrying }),
  fc.record({ kind: fc.constant('finished'), answer: carrying, reason: fc.constantFrom(...REASONS) }),
)

holds('a secret never reaches the saved state or the screen', fc.array(secretEvent, { maxLength: 20 }), events => {
  const state = after(events)
  assert.ok(!JSON.stringify(state).includes('Zq7'))
  assert.ok(!view(state, false, 20).some(line => line.text.includes('Zq7')))
})

test('a secret is hidden before a line is cut to length', () => {
  assert.ok(!clean(`${'x '.repeat(44)}password=${canaryValue}`).includes('Zq7'))
  assert.equal(clean(`log in with password=${canaryValue}`), 'log in with password=[hidden]')
})

test('a question whose words cannot be shown still waits for an answer', () => {
  assert.equal(questionIn(`password: |\n  ${canaryValue}?`), '[hidden]')
  assert.equal(questionIn('token: "open\nShip it?'), '[hidden]')
  assert.equal(questionIn(`The password is ${canaryValue}.\nShip it?`), 'Ship it?')
  assert.equal(questionIn(`Is **password**=${canaryValue} right, or not?`), 'Is password=[hidden] right, or not?')
  assert.equal(questionIn('All finished.'), '')
})

test('a question at the end of a long message is still found', () => {
  assert.equal(questionIn(`${'a line of work\n'.repeat(900)}Ship it?`), 'Ship it?')
})

const LINES = 'a line of work\n'
const KEY_HEADER = `${'-'.repeat(5)}BEGIN PRIVATE KEY${'-'.repeat(5)}`
const LEFT_OPEN = ['password: |\n', 'password:\n', 'The password is\n', 'token: "open\n', 'passphrase for staging:\n', 'fetch -u "admin:open\n', 'x\u0000password:\u0000|\n', 'pass\u200bword: |\n', '\ue000 password: |\n', `${KEY_HEADER}\n`]
const QUOTES = [['`', '`'], ['``', '``'], ['```', '```'], ['"', '"'], ["'", "'"], ['\u201c', '\u201d'], ['\u201e', '\u201c'], ['\u2018', '\u2019']]
const BEFORE_A_QUOTE = ['token: ', 'token=', '--password ', 'The password is ', 'fetch -u ', 'mysql -p']
const CLOSED_LATER = [...BEFORE_A_QUOTE.flatMap(name => QUOTES.map(([open, close]) => [`${name}${open}admin:first\n`, close])), [`${KEY_HEADER}\n`, `\n${KEY_HEADER.replace('BEGIN', 'END')}`]]

test('a value left open before the part that is read hides the closing words', () => {
  for (const opening of [...LEFT_OPEN, ...CLOSED_LATER.map(([opening]) => opening)])
    for (const before of [0, 530, 1100])
      for (const between of [1040, 1070, 1600, 2700]) {
        const answer = `${LINES.repeat(before)}${opening}${LINES.repeat(between)}${canaryValue}?`
        const { said, isMissingWords } = closingRead(answer)
        assert.deepEqual({ opening, before, between, isLeaked: `${said}${closingQuestion(answer, 100)}`.includes('Zq7'), isMissingWords, asked: questionIn(answer) }, { opening, before, between, isLeaked: false, isMissingWords: true, asked: '[hidden]' })
      }
  assert.deepEqual(closingRead(LINES.repeat(6000)), { said: '', isMissingWords: true })
})

test('a value that opens before the part that is read and closes inside it is never shown', () => {
  for (const [opening, close] of CLOSED_LATER)
    for (const before of [0, 530])
      for (const between of [1040, 1600])
        for (const after of [50, 400]) {
          const answer = `${LINES.repeat(before)}${opening}${LINES.repeat(between)}${canaryValue}?${close}\n${LINES.repeat(after)}ok`
          assert.deepEqual({ opening, before, between, after, isLeaked: `${closingRead(answer).said}${questionIn(answer)}${closingQuestion(answer, 100)}`.includes('Zq7') }, { opening, before, between, after, isLeaked: false })
        }
})

test('an apostrophe where a check ends does not close a curly quote', () => {
  for (let shift = 0; shift < 6; shift += 1) {
    const answer = `${'x'.repeat(shift)} token: \u2018first\n${'don\u2019t '.repeat(5000)}\n${canaryValue}?\u2019`
    assert.ok(!closingRead(answer).said.includes('Zq7'), String(shift))
  }
})

test('a value that ends before the part that is read leaves the closing words', () => {
  const ended = [`password: ${canaryValue}\n`, `password: "${canaryValue}"\n`, `${KEY_HEADER}\n${LINES.repeat(200)}${KEY_HEADER.replace('BEGIN', 'END')}\n`, 'Rotate the token\n', '\ue000\n']
  for (const value of ended)
    for (let before = 0; before <= 1100; before += 110) {
      const answer = `${LINES.repeat(before)}${value}${LINES.repeat(1200)}Ship it?`
      const { said, isMissingWords } = closingRead(answer)
      assert.deepEqual({ value, before, isRead: said.endsWith('Ship it?'), isMissingWords, asked: questionIn(answer) }, { value, before, isRead: true, isMissingWords: false, asked: 'Ship it?' })
    }
})

test('words after a long run of hidden lines still reach the small model', () => {
  const { said, isMissingWords } = closingRead(`${LINES.repeat(1100)}${`${'aB3dE6gH9k'.repeat(6)}\n`.repeat(180)}The deploy is still open.\n${LINES.repeat(300)}`)
  assert.deepEqual({ isRead: said.includes('The deploy is still open.'), isMissingWords }, { isRead: true, isMissingWords: false })
})

test('steps that differ only in what is hidden each keep their own entry without leaking', () => {
  const state = reduce(EMPTY, {
    kind: 'listed',
    items: ['Rotate password: A', 'Rotate password: B'].map((title, at) => ({ id: `plan:${at}`, title, status: at === 0 ? 'in_progress' : 'pending' })),
  })
  assert.deepEqual(state.steps.map(step => step.content), ['Rotate password: [hidden]', 'Rotate password: [hidden]'])
})

test('words saved unhidden are hidden where the row is drawn', () => {
  const saved = { ...EMPTY, steps: [{ id: '1', content: `log in with password=${canaryValue}`, status: 'pending' }], ask: `use token=${canaryValue}?`, waits: 1, waitingOn: `unlock with otp ${canaryValue}` }
  for (const state of [saved, { ...saved, ask: '' }]) assert.ok(!view(state, false, 8).some(line => line.text.includes('Zq7')))
})

test('words saved by the earlier version are hidden as they are carried over', () => {
  const old = { steps: [{ id: '1', content: `log in with password=${canaryValue}`, status: 'pending' }], ask: `use token=${canaryValue}`, isStopped: false }
  assert.ok(!JSON.stringify(carried(old)).includes('Zq7'))
})

test('a name the hider would mask gives way to the task type, where main showed it', () => {
  const held = [`unlock with otp ${canaryValue}`, `Send code otp: ${canaryValue}`, `Ask pswd: ${canaryValue}`]
  for (const description of held) {
    assert.equal(waitingOn({ background_tasks: [{ description, type: 'shell' }] }), 'a command', description)
    assert.equal(view({ ...EMPTY, waits: 1, waitingOn: description, outcome: 'done' }, false, 8)[0].text, HEADLINES.waiting, description)
  }
})

test('a question longer than the hider reads still waits for an answer', () => {
  const state = reduce(EMPTY, { kind: 'asked', question: `${'x'.repeat(9000)}?` })
  assert.equal(view(state, false, 8)[1].text, '→ [hidden]')
})

test('a question after code that began before the part that is read keeps its words', () => {
  const answer = `\`\`\`\n${'a line of code\n'.repeat(1200)}\`\`\`\nShip it?\n\`\`\`\nx\n\`\`\``
  assert.equal(questionIn(answer), 'Ship it?')
})

test('a closing message of wide signs, control characters, open calls or a commented table is read at most 14 times as slowly as plain words', () => {
  const plain = 'The token is refreshed on every login.\n'.repeat(500).slice(0, 16_000)
  const took = said => {
    const started = performance.now()
    closingRead(said)
    return performance.now() - started
  }
  const table = `CREATE TABLE user_tokens(\n${'  name text, -- the column\n'.repeat(20)}  state text DEFAULT 'open' -- open\n);`
  for (const unit of ['password=a1 key=b2 \u0000\uff1a ', 'password\uff1aabcd1 \u0000', '#pass(a, \n  ', '# auth(user, (a, b\n', table]) {
    const said = unit === table ? table : unit.repeat(16_000).slice(0, 16_000)
    const rounds = Array.from({ length: 12 }, () => [took(said), took(plain)])
    const [wide, words] = [0, 1].map(at => Math.min(...rounds.map(round => round[at])))
    assert.ok(wide < 14 * words, `${JSON.stringify(unit)} took ${wide} ms and plain words took ${words} ms`)
  }
})

test('bottomAction covers every strip standing state', () => {
  const states = Object.keys(HEADLINES)
  for (const canArchive of [false, true]) {
    for (const stands of states) {
      const action = bottomAction(stands, canArchive)
      if (stands === 'done') assert.deepEqual(action, canArchive ? BOTTOM_ACTIONS.archive : null)
      else if (stands === 'left' || stands === 'stopped' || stands === 'unknown') assert.deepEqual(action, BOTTOM_ACTIONS.continue)
      else if (stands === 'waiting') assert.deepEqual(action, BOTTOM_ACTIONS.check)
      else if (stands === 'stuck') assert.deepEqual(action, BOTTOM_ACTIONS.steer)
      else assert.equal(action, null)
    }
  }
})
