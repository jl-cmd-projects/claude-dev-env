import { test } from 'node:test'
import assert from 'node:assert/strict'
import fc from 'fast-check'
import { EMPTY, HEADLINES, clean, isFromPerson, questionAsked, questionIn, reduce, taskEvent, view, waitingOn } from '../hooks/strip.ts'

const RUNS = { numRuns: 3000 }
const REASONS = ['answer', 'aborted', 'refusal', 'error']

const word = fc.constantFrom('Build', 'Test', 'Ship', 'it', '?', '*', '`', '\n', '  ', 'x'.repeat(90))
const text = fc.oneof(fc.array(word, { maxLength: 6 }).map(parts => parts.join(' ')), fc.string({ maxLength: 200 }))
const status = fc.oneof(fc.constantFrom('pending', 'in_progress', 'completed'), fc.constantFrom('deleted', '', 'nonsense', '__proto__', 'constructor'))
const id = fc.oneof(fc.constantFrom('1', '2', '3'), fc.string({ maxLength: 3 }))
const position = fc.integer({ min: -2, max: 8 })
const event = fc.oneof(
  fc.record({ kind: fc.constant('listed'), items: fc.array(fc.record({ content: text, status }), { maxLength: 8 }) }),
  fc.record({ kind: fc.constant('moved'), advance: fc.boolean(), done: fc.array(position, { maxLength: 3 }), start: position }),
  fc.record({ kind: fc.constant('created'), id, content: text }),
  fc.record({ kind: fc.constant('changed'), id, content: text, status }),
  fc.record({ kind: fc.constant('asked'), question: text }),
  fc.record({ kind: fc.constant('answered') }),
  fc.record({ kind: fc.constant('replied') }),
  fc.record({ kind: fc.constant('finished'), answer: text, reason: fc.constantFrom(...REASONS) }),
  fc.record({ kind: fc.constant('started') }),
  fc.record({ kind: fc.constant('waiting'), count: fc.integer({ min: 0, max: 3 }) }),
  fc.record({ kind: fc.constant('judged'), outcome: fc.constantFrom('left', 'unknown', 'done') }),
)
const history = fc.array(event, { maxLength: 25 })
const after = events => events.reduce(reduce, EMPTY)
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
  const isDone = !state.ask && !isWorking && state.waits === 0 && state.outcome === 'done' && state.steps.every(step => !step.content || step.status === 'completed')
  assert.ok(Object.values(HEADLINES).includes(lines[0].text))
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

holds('a question is never hidden', screen, ([events, isWorking, maxRows]) => {
  const state = after(events)
  assert.equal(view(state, isWorking, maxRows).some(line => line.tone === 'ask'), state.ask !== '')
})

holds('the step in hand is shown whenever there is room for it', screen, ([events, isWorking, maxRows]) => {
  const state = after(events)
  const lines = view(state, isWorking, maxRows)
  const hasCurrent = state.steps.some(step => step.status === 'in_progress' && step.content !== '')
  if (hasCurrent && maxRows >= 3) assert.equal(lines.filter(line => line.tone === 'current').length, 1)
  assert.ok(lines.filter(line => line.tone === 'current').length <= 1)
})

holds('steps stay well formed after any history', history, events => {
  const { steps } = after(events)
  assert.equal(new Set(steps.map(step => step.id)).size, steps.length)
  assert.ok(steps.every(step => step.content === clean(step.content) && ['pending', 'in_progress', 'completed'].includes(step.status)))
  assert.ok(steps.filter(step => step.status === 'in_progress').length <= 1)
})

holds('a question stays until the person replies or a new one replaces it', fc.tuple(history, event), ([events, next]) => {
  const before = after(events)
  const then = reduce(before, next)
  const mayClear = next.kind === 'replied' || next.kind === 'answered'
  if (before.ask && !mayClear) assert.notEqual(then.ask, '')
})

holds('advancing never undoes finished work', history, events => {
  const before = after(events)
  const then = reduce(before, { kind: 'moved', advance: true, done: [], start: 0 })
  const finished = new Set(then.steps.filter(step => step.status === 'completed').map(step => step.id))
  assert.ok(before.steps.filter(step => step.status === 'completed').every(step => finished.has(step.id)))
})

holds('the same event twice changes nothing more', fc.tuple(history, event), ([events, next]) => {
  fc.pre(next.kind !== 'moved')
  const once = reduce(after(events), next)
  assert.deepEqual(reduce(once, next), once)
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

holds('every distinct step is on screen or counted', fc.tuple(history, fc.integer({ min: 4, max: 30 })), ([events, maxRows]) => {
  const state = after(events)
  const distinct = new Set(state.steps.map(step => step.content).filter(content => content !== '')).size
  const lines = view(state, true, maxRows)
  const more = lines.map(line => /^\+(\d+) more$/.exec(line.text)).find(Boolean)
  const shown = lines.filter(line => line.tone === 'current' || (line.tone === 'step' && !line.text.startsWith('+'))).length
  assert.equal(shown + Number(more?.[1] ?? 0), distinct)
})

const anything = fc.anything({ maxDepth: 3 })
const toolName = fc.oneof(fc.constantFrom('mcp__ccd_turn__update_plan', 'TodoWrite', 'TaskCreate', 'TaskUpdate', 'AskUserQuestion', 'Bash'), anything)
const call = fc.record(
  { tool: toolName, items: anything, todos: anything, done: anything, start: anything, advance: anything, taskId: anything, subject: anything, status: anything, questions: anything },
  { requiredKeys: ['tool'] },
)

holds('no tool call, however malformed, can break the strip', fc.tuple(history, call, anything), ([events, raw, result]) => {
  const event = taskEvent(raw, result)
  const state = event ? reduce(after(events), event) : after(events)
  const question = questionAsked(raw)
  view(question ? reduce(state, { kind: 'asked', question }) : state, true, 10)
})

holds("a helper agent's tool calls never touch the strip", fc.tuple(call, anything, fc.string()), ([raw, result, agentId]) => {
  assert.equal(taskEvent({ ...raw, agentId }, result), null)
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

test('done needs every step finished but the one the agent ended on', () => {
  fc.assert(
    fc.property(fc.array(fc.constantFrom('pending', 'in_progress', 'completed'), { minLength: 1 }), statuses => {
      const state = reduce(EMPTY, { kind: 'listed', items: statuses.map((status, index) => ({ content: `step ${index}`, status })) })
      const ended = [{ kind: 'finished', answer: 'Merged.', reason: 'answer' }, { kind: 'judged', outcome: 'done' }].reduce(reduce, state)
      const isDone = view(ended, false, 40)[0].text === HEADLINES.done
      const rest = statuses.filter(status => status !== 'completed')
      assert.equal(isDone, rest.length === 0 || (rest.length === 1 && rest[0] === 'in_progress'))
    }),
    { numRuns: 3000 },
  )
})

test('a same-named unfinished step is never hidden behind a finished one', () => {
  const state = reduce(EMPTY, { kind: 'listed', items: [{ content: 'A', status: 'completed' }, { content: 'A', status: 'pending' }] })
  assert.deepEqual(view(state, false, 8).map(line => line.text), [HEADLINES.left, '○ A'])
})

test('advancing skips a deleted step', () => {
  const listed = reduce(EMPTY, { kind: 'listed', items: [{ content: 'A', status: 'deleted' }, { content: 'B', status: 'pending' }] })
  const state = reduce(listed, { kind: 'moved', advance: true, done: [], start: 0 })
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

test('a command or a secret never reaches the waiting line or the saved state', () => {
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
  ]
  for (const description of held) assert.equal(waitingOn({ background_tasks: [{ description, type: 'shell' }] }), 'a command', description)
  assert.equal(waitingOn({ background_tasks: [{ description: `deploy ${canary}`, command: `deploy ${canary}`, type: 'shell' }] }), 'a command')
  assert.equal(waitingOn({ background_tasks: [{ command: canary, type: canary }] }), 'a background task')
})

test('a description carrying a secret in any shape is not shown', () => {
  const canary = 'zqcanary'
  const held = [
    `docker login -p ${canary}`,
    `redis-cli -a ${canary}`,
    `send X-Auth: ${canary}`,
    `push with ${'gl'}pat-Ab3${canary}Cd9`,
    `call with ${'AI'}zaSyB3${canary}Qd9`,
    `sign in as admin:${canary}`,
    `log in with pass: ${canary}`,
    `set DB_PASS: ${canary}`,
    `sshpass ${canary}`,
    `use session 3f2b8c1e-9a4d-4e6f-b1c2-7d8e9f0a1b2c`,
    `unlock with pin ${canary}`,
    `call with auth ${canary}`,
    `decrypt with key ${canary}`,
    `unlock with Zq7${canary}`,
    `${'word '.repeat(100)}${canary}`,
  ]
  for (const description of held) assert.equal(waitingOn({ background_tasks: [{ description, type: 'shell' }] }), 'a command', description)
})

test('a description that repeats or quotes the command, however spaced, is not shown', () => {
  const pairs = [
    ['flush the zqcanary cache', 'flush   the zqcanary\ncache'],
    ['flush   the zqcanary', 'flush the zqcanary'],
    ['Run make zqcanary now', 'make zqcanary'],
    ['flush the zqcanary', 'cd app && flush  the "zqcanary" --now'],
  ]
  for (const [description, command] of pairs) assert.equal(waitingOn({ background_tasks: [{ description, command, type: 'shell' }] }), 'a command', description)
})

test('a command that handles a credential hides its description', () => {
  for (const command of ['sshpass -p zqword host', 'docker login -p zqword', 'DB_PASSWORD_FILE=x ./run zqword', 'gh auth login', 'curl https://admin:zqword@db/x', 'API_KEY zqword ./sync']) {
    assert.equal(waitingOn({ background_tasks: [{ description: 'Deploy zqword', command, type: 'shell' }] }), 'a command', command)
  }
})

test('a flag or assignment value of any shape that the description repeats is not shown', () => {
  const pairs = [
    ['4821', 'unzip -P 4821 a.zip'],
    ['q7x', 'unzip -P q7x a.zip'],
    ['let-me', 'unzip -P let-me a.zip'],
    ['letme', 'tool -u bob:letme host'],
    ['letme', 'unzip -P "my letme" a.zip'],
    ['letme', 'tool -P letme;echo done'],
    ['letme', 'tool -p=letme'],
    ['letme', 'tool -vp letme'],
    ['letme', 'tool --pw letme'],
    ['letme', 'tool --pw=letme'],
    ['letme', "tool --pw='letme'"],
    ['letme', 'PW=letme tool'],
    ['letmein', 'mysql -pletmein main'],
  ]
  for (const [value, command] of pairs) {
    assert.equal(waitingOn({ background_tasks: [{ description: `Unzip with ${value}`, command, type: 'shell' }] }), 'a command', command)
  }
})

test('each word for a password or credential hides the description', () => {
  const words = 'password passwd passphrase passcode pswd pwd sshpass secret token credential cookie bearer authorization pass pin otp auth key apikey pw cred'
  for (const word of words.split(' ')) assert.equal(waitingOn({ background_tasks: [{ description: `use the ${word} zqword`, type: 'shell' }] }), 'a command', word)
})

test('a long word the description shares with a path in its command is not shown', () => {
  const task = { description: 'Read zqcanaryword', command: 'cat zqcanaryword.json', type: 'shell' }
  assert.equal(waitingOn({ background_tasks: [task] }), 'a command')
})

test('a description and its command that hold each other whole are not shown', () => {
  const pairs = [['flush zq', 'make flush/zq'], ['Run go ab cd now', 'go ab.cd'], ['Connect with ABC', 'tool abc']]
  for (const [description, command] of pairs) assert.equal(waitingOn({ background_tasks: [{ description, command, type: 'shell' }] }), 'a command', command)
})

test('a description with one very long token is not a name', () => {
  assert.equal(waitingOn({ background_tasks: [{ description: 'Open abcdefghij/abcdefghij/abcdefghij', type: 'shell' }] }), 'a command')
})

test('a secret attached to, quoted in or clustered with a short flag is not shown', () => {
  const commands = ['mysql -pletme! main', 'mysql -vpletme!x main', 'mysql -plet!me main', 'tool xxletmexx', 'mysql -v -pletme main', 'mysql -vpletme main', 'mysql "-pletme" main', `python -c "run(['mysql','-pletme'])"`]
  for (const command of commands) assert.equal(waitingOn({ background_tasks: [{ description: 'Dump the database with letme', command, type: 'shell' }] }), 'a command', command)
  assert.equal(waitingOn({ background_tasks: [{ description: 'Unzip with 4821', command: 'mysql "-p4821" main', type: 'shell' }] }), 'a command')
})

test('a secret inside a login, a link, a host or a slash switch is not shown', () => {
  const commands = ['curl bob:letme@host.com/report', 'curl https://host.com/hook/letme', 'curl https://host.com/bot12:letme/send', 'tool /p:letme a.zip', 'curl host.com/hook/letme']
  for (const command of commands) assert.equal(waitingOn({ background_tasks: [{ description: 'Fetch the report with letme', command, type: 'shell' }] }), 'a command', command)
  assert.equal(waitingOn({ background_tasks: [{ description: 'Unzip with 4821', command: 'tool host.com:4821', type: 'shell' }] }), 'a command')
})

test('an argument ending in a period is not shown', () => {
  assert.equal(waitingOn({ background_tasks: [{ description: 'Unzip with letme.', command: 'tool letme.', type: 'shell' }] }), 'a command')
})

test('a description about signing in or a numbered code is not shown', () => {
  for (const description of ['Login as admin with letme', 'Log in as admin with letmein', 'Sign in with code 4821', 'Signing in as letme', 'Use code 4821']) {
    assert.equal(waitingOn({ background_tasks: [{ description, command: './run.sh', type: 'shell' }] }), 'a command', description)
  }
})

test('a program name, an assignment in front of it and an exact short word are not shown', () => {
  const pairs = [['qzx', 'qzx'], ['Open q7x', 'X=q7x tool'], ['Abc check', 'tool Abc']]
  for (const [description, command] of pairs) assert.equal(waitingOn({ background_tasks: [{ description, command, type: 'shell' }] }), 'a command', command)
})

const marked = fc.tuple(fc.stringMatching(/^[a-z]{3,6}$/), fc.constantFrom('!', '?', '#', '%', '^', '~', '*', '+', ':', ',', '.'), fc.stringMatching(/^[a-z0-9]{0,3}$/))
const attaching = fc.constantFrom('tool -pVALUE', 'tool -vpVALUE', 'tool "-pVALUE"', 'tool xVALUE', 'tool --pin=VALUE', 'tool /p:VALUE')

holds('a marked value attached to or buried in an argument never reaches the waiting line', fc.tuple(marked, attaching), ([[word, mark, tail], shape]) => {
  const command = shape.replace('VALUE', () => `${word}${mark}${tail}`)
  assert.equal(waitingOn({ background_tasks: [{ description: `Open ${word}`, command, type: 'shell' }] }), 'a command', command)
})

test('a plain argument the description repeats is not shown', () => {
  for (const command of ['tool letmein', 'tool /p letmein', 'echo letmein | unzip a.zip', 'deploy --env prod "letmein";done', 'tool letmein&&true']) {
    assert.equal(waitingOn({ background_tasks: [{ description: 'Connect with Letmein', command, type: 'shell' }] }), 'a command', command)
  }
})

test('an argument mixing letters with other marks is not shown', () => {
  const pairs = [['Connect q7x', 'unlock q7x'], ['Unlock with let-me', 'unlock let-me'], ['Connect with ab12', 'tool ab12'], ['Unzip with q7x', 'unzip "-P" q7x a.zip']]
  for (const [description, command] of pairs) assert.equal(waitingOn({ background_tasks: [{ description, command, type: 'shell' }] }), 'a command', command)
})

const passedSecret = fc.oneof(
  fc.stringMatching(/^[a-z]{1,3}[0-9][a-z0-9]{0,2}$/),
  fc.stringMatching(/^[0-9]{1,5}$/),
  fc.stringMatching(/^[a-z]{1,3}$/),
  fc.stringMatching(/^[a-z]{1,3}\/[a-z]{1,3}$/),
)
const passing = fc.constantFrom('tool VALUE', 'tool -p VALUE', 'tool -pVALUE', 'tool -a "VALUE"', 'tool --pin=VALUE', 'PIN=VALUE tool', 'echo VALUE | tool', "sh -c 'tool VALUE'")

holds('a value a command passes never reaches the waiting line', fc.tuple(passedSecret, passing), ([value, shape]) => {
  const named = waitingOn({ background_tasks: [{ description: `Open ${value}`, command: shape.replace('VALUE', value), type: 'shell' }] })
  assert.equal(named, 'a command')
})

test('a number, a short word or a path the command passes is not shown', () => {
  const pairs = [['Unlock 4821', 'unlock 4821'], ['Connect with abc', 'tool abc'], ['Open ab/cd', 'tool ab/cd'], ['Open (ab/cd).', 'tool ab/cd'], ['Watch PR #3160', 'bash watch.sh 3160']]
  for (const [description, command] of pairs) assert.equal(waitingOn({ background_tasks: [{ description, command, type: 'shell' }] }), 'a command', command)
})

test('a path argument does not hide the words inside it', () => {
  for (const [description, command] of [['Run the cart tests', 'python -m pytest tests/test_cart.py'], ['Run the strip tests', 'npm run test'], ['Lint the cart', 'lint ./src/cart.py'], ['Run the slow build', 'sleep 60'], ['Run the strip tests', 'runner --tests --all']]) {
    assert.equal(waitingOn({ background_tasks: [{ description, command, type: 'shell' }] }), description)
  }
})

test('a flag followed by a very long gap is read quickly', () => {
  const task = { description: 'Unzip with letme', command: `tool -p${' '.repeat(200000)}letme`, type: 'shell' }
  const startedAt = performance.now()
  assert.equal(waitingOn({ background_tasks: [task] }), 'a command')
  assert.ok(performance.now() - startedAt < 1000)
})

test('a description with no letter or digit is not a name', () => {
  for (const description of ['...', '…', '( - )']) assert.equal(waitingOn({ background_tasks: [{ description, type: 'shell' }] }), 'a command', description)
})

test('a one word command does not hide a description that uses the word', () => {
  for (const [description, command] of [['Make sure the migrations run', 'make'], ['Test the parser', 'test']]) {
    assert.equal(waitingOn({ background_tasks: [{ description, command, type: 'shell' }] }), description)
  }
})

test('tasks sharing a name are each still counted', () => {
  const shell = { type: 'shell' }
  assert.equal(waitingOn({ background_tasks: [shell, shell, shell] }), 'a command +2 more')
  assert.equal(waitingOn({ background_tasks: [shell, shell, { type: 'subagent' }] }), 'a command · a helper +1 more')
  assert.equal(waitingOn({ session_crons: [{}, {}] }), 'a scheduled check +1 more')
})

test('plain descriptions keep their words', () => {
  for (const description of ['Watch the review checks', 'Run pytest in tests/', 'Build the passing-state page', 'Watch GitHub checks on PR #3160', 'Run the e2e suite (step 2)']) {
    assert.equal(waitingOn({ background_tasks: [{ description, type: 'shell' }] }), description)
  }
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
