import type { On } from 'claude-code'
import { expect, test } from 'claude-code/testing'
import type { Engine } from 'claude-code/testing'

import type { Journal } from '../types'
import { stuckOn } from './journal.ts'
import { EMPTY_JOURNAL } from './steps.ts'

type Reply = Record<string, unknown> | Error

let startOwnTurn: (text: string) => Promise<unknown>

function kept(on: On, replies: Record<string, Reply> = {}, all: Journal[] = []): () => Journal {
  on('state.set', (_, e, next) => {
    if (e.key === 'journal') all.push((e.value as { value: Journal }).value)
    return next(e)
  })
  on('tool.call', (_, e) => {
    const reply = replies[String((e as { command?: string }).command ?? e.tool)] ?? { result: {}, text: 'fine' }
    if (reply instanceof Error) throw reply
    return reply as never
  })
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('turn.complete', () => ({ text: '' }))
  on('prompt.submit', async (_, e) => {
    if (e.text.includes('BLOCKED')) return { drop: 'a hook said no' }
    if (e.text.includes('STALLED')) await new Promise(() => undefined)
    if (e.turnId === undefined) await startOwnTurn(e.text)
    return { text: e.text }
  })
  on('classic.Stop' as never, (() => ({})) as never)
  on('session.end', (_, e) => ({ sessionId: e.sessionId }))
  return () => all.at(-1) ?? EMPTY_JOURNAL
}

const call = ($: Engine, input: Record<string, unknown>) => $.tool.call(input as never)
const bash = ($: Engine, id: string, command: string) => call($, { tool: 'Bash', tool_use_id: id, command, description: 'Check the work' })
const plan = ($: Engine, ...steps: [string, string][]) => call($, { tool: 'TodoWrite', todos: steps.map(([content, status]) => ({ content, status, activeForm: '' })) })
const stop = ($: Engine, background_tasks?: unknown[]) => $.classic.Stop({ background_tasks, session_crons: [] } as never)
const startTurn = ($: Engine, text = '') => $.turn.start({ text, turnId: 't' })
const prompt = ($: Engine, text: string, kind = 'composer', extra = {}) => {
  startOwnTurn = own => startTurn($, own)
  return $.prompt.submit({ text, wait: false, origin: { kind }, ...extra } as never)
}
const endTurn = ($: Engine, answer: string, extra = {}) => $.turn.complete({ answer, reason: 'answer', turnId: 't', durationMs: 1, isAborted: false, ...extra } as never)
const say = ($: Engine, text: string, extra = {}) =>
  $.session.append({ door: 'response', origin: { kind: 'model', model: 'm' }, uuid: text, message: { type: 'assistant', role: 'assistant', content: [{ type: 'text', text }] }, ...extra } as never)

const steps = ({ steps }: Journal) => steps.map(step => [step.title, step.status])
const actions = ({ actions }: Journal) => actions.map(action => [action.label, action.outcome])

test('a turn is recorded: the request, each step, each action, what it said and how it ended', async ($, on) => {
  const now = kept(on, { 'npm test': { result: {}, text: 'failed', isError: true } })
  await prompt($, 'Make the login test pass today')
  await plan($, ['Find the cause', 'in_progress'], ['Fix it', 'pending'])
  await say($, 'The cookie expires far too early. Let me run the tests.')
  await call($, { tool: 'Read', tool_use_id: 'a', file_path: '/work/login.ts' })
  expect(now().now.sentence).toBe('Running the tests.')
  await plan($, ['Find the cause', 'completed'], ['Fix it', 'in_progress'])
  await bash($, 'b', 'npm test')
  expect(steps(now())).toEqual([['Find the cause', 'completed'], ['Fix it', 'in_progress']])
  expect(actions(now())).toEqual([['Read login.ts', 'passed'], ['Check the work', 'failed']])
  expect(now().actions.map(action => action.stepId)).toEqual(now().steps.map(step => step.id))
  expect(now().request).toBe('Make the login test pass today')
  expect(now().steps[0]?.learned).toBe('The cookie expires far too early.')
  await endTurn($, 'Both versions work.\n\nShould I ship the smaller one?')
  expect(now().ending).toBe('finished')
  expect(now().question).toBe('Should I ship the smaller one?')
})

test('the task tools and the desktop plan tool are recorded as steps', async ($, on) => {
  const now = kept(on, { TaskCreate: { result: { task: { id: '7', subject: 'Ship it' } } } })
  await call($, { tool: 'TaskCreate', subject: 'Ship it' })
  await call($, { tool: 'TaskUpdate', taskId: '7', status: 'in_progress' })
  expect(steps(now())).toEqual([['Ship it', 'in_progress']])
  await call($, { tool: 'mcp__ccd_turn__update_plan', items: [{ content: 'Build it', status: 'in_progress' }, { content: 'Test it', status: 'pending' }] })
  await call($, { tool: 'mcp__ccd_turn__update_plan', advance: true })
  expect(steps(now())).toEqual([['Build it', 'completed'], ['Test it', 'in_progress']])
})

test('a refused step call leaves the recorded steps as they were', async ($, on) => {
  const replies: Record<string, Reply> = { TaskCreate: { result: { task: { id: '7', subject: 'Ship it' } } } }
  const now = kept(on, replies)
  await call($, { tool: 'TaskCreate', subject: 'Ship it' })
  for (const refusal of [{ result: {}, isError: true }, { deny: 'not allowed' }, { result: { success: false } }]) {
    replies.TaskUpdate = refusal
    await call($, { tool: 'TaskUpdate', taskId: '7', status: 'completed' })
    expect(steps(now())).toEqual([['Ship it', 'pending']])
  }
})

test('words the session files a second time stay with the step they were said in', async ($, on) => {
  const now = kept(on)
  const words = 'The cookie expires far too early in every browser.'
  await plan($, ['Find the cause', 'in_progress'], ['Fix it', 'pending'])
  await say($, words)
  await plan($, ['Find the cause', 'completed'], ['Fix it', 'in_progress'])
  await say($, words)
  expect(now().steps.map(step => step.learned)).toEqual([words, ''])
})

test('a record that cannot be saved leaves the strip itself working', async ($, on) => {
  const asks: string[] = []
  on('turn.complete', () => ({ text: '' }))
  on('state.set', (_, e, next) => {
    if (e.key === 'journal') return { deny: 'full' } as never
    asks.push(String((e.value as { value: { ask?: string } }).value?.ask))
    return next(e)
  })
  await endTurn($, 'Ship it?')
  expect(asks.at(-1)).toBe('Ship it?')
})

test('a question is recorded while it waits, and clears even when its call fails', async ($, on) => {
  const all: Journal[] = []
  const now = kept(on, { AskUserQuestion: new Error('closed') }, all)
  await call($, { tool: 'AskUserQuestion', questions: [{ question: 'Ship it today?' }] }).catch(() => undefined)
  expect(all.map(each => each.question)).toEqual(['Ship it today?', ''])
  expect(now().actions).toEqual([])
})

test('an action whose call throws reads stopped', async ($, on) => {
  const now = kept(on, { boom: new Error('cut off') })
  await bash($, 'a', 'boom').catch(() => undefined)
  expect(actions(now())).toEqual([['Check the work', 'stopped']])
})

test('the sentence that asks for work is kept as the goal, and a nudge after it changes nothing', async ($, on) => {
  const now = kept(on)
  await prompt($, 'Fix the footer. The links overlap on phones.')
  expect(now().goal).toBe('Fix the footer.')
  await prompt($, 'Ship it')
  expect(now().goal).toBe('Fix the footer.')
  await prompt($, 'Continue until it works. Add dark mode')
  expect(now().goal).toBe('Add dark mode')
})

test('a clear request after a credential line starts over, also in the middle of a plan', async ($, on) => {
  const now = kept(on)
  await prompt($, 'Fix the signup form now')
  await plan($, ['Read signup code', 'completed'], ['Fix signup form', 'in_progress'])
  await prompt($, 'token: abc\nAdd the key to the deploy settings')
  expect([now().ask, now().goal, now().request]).toEqual([2, 'Add the key to the deploy settings', 'token: [hidden]'])
})

test('only what a person sends is recorded as a request', async ($, on) => {
  const now = kept(on)
  await prompt($, 'Make the login test pass today')
  for (const kind of ['task-notification', 'scheduled-trigger', 'peer', 'peer-send-message', 'plugin', 'auto-continuation', 'observer', 'observer-activity']) await prompt($, 'Some news that nobody typed', kind)
  await prompt($, 'A note the app added itself', 'composer', { isMeta: true })
  expect(now().request).toBe('Make the login test pass today')
  await prompt($, '/review the signup page for bugs', 'composer', { command: { name: 'review', args: '' } })
  expect(now().request).toBe('review the signup page for bugs')
  await prompt($, '<bash-stdout>1 failed</bash-stdout> please fix this login test')
  expect(now().request).toContain('please fix this login test')
})

test('a prompt that a hook blocks leaves the record alone', async ($, on) => {
  const now = kept(on)
  await prompt($, 'Make the login test pass today')
  await bash($, 'a', 'npm test')
  await prompt($, 'BLOCKED and never run any of this')
  await startTurn($, 'BLOCKED and never run any of this')
  expect(now().request).toBe('Make the login test pass today')
  expect(actions(now())).toEqual([['Check the work', 'passed']])
})

test('a message sent during a turn becomes the request when its own turn starts', async ($, on) => {
  const now = kept(on)
  await prompt($, 'Make the login test pass today')
  await prompt($, 'Afterwards write the release notes please', 'composer', { turnId: 't' })
  await bash($, 'a', 'npm test')
  await endTurn($, 'The login test passes.')
  expect([now().request, ...actions(now())]).toEqual(['Make the login test pass today', ['Check the work', 'passed']])
  await startTurn($, 'Afterwards write the release notes please')
  expect(now().request).toBe('Afterwards write the release notes please')
})

test('a slash command becomes the request when its own turn starts, and a message sent before it keeps its place', async ($, on) => {
  const now = kept(on)
  const turnOf = (name: string, given = '') => `<command-message>${name}</command-message>\n<command-name>/${name}</command-name>${given && `\n<command-args>${given}</command-args>`}`
  const asked = [`${turnOf('fix')} what does this tag mean`, `What does this tag mean ${turnOf('fix')}`]
  const midTurn = (text: string, extra = {}) => prompt($, text, 'composer', { turnId: 't', ...extra })
  await prompt($, 'Run the slow check')
  await midTurn('Afterwards write the release notes please')
  for (const text of asked) await midTurn(text)
  for (const [name, args] of [['gone', ''], ['tidy', 'the  "login"\nbanner'], ['tidy', 'the footer'], ['tidy', '']] as const) await midTurn(`/${name} ${args}`, { command: { name: `plug:${name}`, args } })
  const requests: string[] = []
  for (const text of [turnOf('plug:tidy', 'the  "login"\nbanner'), 'Afterwards write the release notes please', turnOf('plug:tidy', 'the footer'), turnOf('plug:tidy'), ...asked]) {
    await startTurn($, text)
    requests.push(now().request)
    await endTurn($, 'Done.')
  }
  expect(requests).toEqual(['Run /tidy the "login" banner', 'Afterwards write the release notes please', 'Run /tidy the footer', 'Run /tidy', ...asked.map(text => text.replaceAll('\n', ' '))])
})

for (const [what, start] of [
  ['the person answers', ($: Engine) => prompt($, 'yes')],
  ['a background task reports', ($: Engine) => prompt($, 'The build is done', 'task-notification')],
  ['a shell command runs', ($: Engine) => startTurn($, '<bash-stdout>hello</bash-stdout>')],
] as const) {
  test(`a message that never got a turn of its own is no request when ${what}`, async ($, on) => {
    const now = kept(on)
    await prompt($, 'Make the login test pass today')
    await prompt($, 'The Safari case does not matter here', 'composer', { turnId: 't' })
    await bash($, 'a', 'npm test')
    await endTurn($, 'Shall I merge it?')
    await start($)
    expect([now().request, now().ask, ...actions(now())]).toEqual(['Make the login test pass today', 1, ['Check the work', 'passed']])
  })
}

for (const [what, start] of [
  ['message', ($: Engine) => prompt($, 'yes')],
  ['shell command', ($: Engine) => startTurn($, '<bash-stdout>hello</bash-stdout>')],
  ['slash command', ($: Engine) => startTurn($, '<command-message>fix</command-message>\n<command-name>/fix</command-name>')],
] as const) {
  test(`a message cut off while its hook runs is no request of the next ${what}`, async ($, on) => {
    const now = kept(on)
    await prompt($, 'Make the login test pass today')
    void prompt($, 'STALLED tidy the old release notes').catch(() => undefined)
    await start($)
    await endTurn($, 'Done.')
    await startTurn($, 'STALLED')
    expect([now().request, now().ask]).toEqual(['Make the login test pass today', 1])
  })
}

test('a message waiting when the session is cleared is forgotten', async ($, on) => {
  const now = kept(on)
  await prompt($, 'Make the login test pass today')
  await prompt($, 'Afterwards write the release notes please', 'composer', { turnId: 't' })
  await $.session.end({ reason: 'clear', sessionId: 's' } as never)
  await startTurn($, 'Afterwards write the release notes please')
  expect(now().request).toBe('')
})

test('a command that only prints the interrupt words keeps its own result', async ($, on) => {
  const now = kept(on, { 'cat notes': { result: {}, text: '[Request interrupted by user]' }, 'npm test': { result: {}, text: 'Exit code 1\nexpected "[Request interrupted by user for tool use]"\n[Request interrupted by user] was missing: 1 failed\nfailed', isError: true } })
  await bash($, 'a', 'npm test')
  await bash($, 'b', 'npm test')
  expect(stuckOn(now())?.id).toBe('b')
  await bash($, 'c', 'cat notes')
  expect(now().actions.at(-1)?.outcome).toBe('passed')
})

test('commands the person interrupts read stopped, and never stuck', async ($, on) => {
  const cut = { result: {}, text: 'Exit code 137\n[Request interrupted by user for tool use]', isError: true }
  const now = kept(on, { 'sleep 20': cut, 'sleep 21': cut })
  await bash($, 'a', 'sleep 20')
  await bash($, 'b', 'sleep 21')
  expect(now().actions.map(action => action.outcome)).toEqual(['stopped', 'stopped'])
  expect(stuckOn(now())).toBe(null)
})

test('a helper is one action that counts its calls, takes its name from the stop and ends with its own turn', async ($, on) => {
  const now = kept(on, { Agent: { result: { status: 'async_launched', agentId: 'h1' }, text: 'started' } })
  await call($, { tool: 'Agent', tool_use_id: 'a', description: 'Map the parser', prompt: 'x' })
  await call($, { tool: 'Read', tool_use_id: 'b', file_path: '/work/b.ts', agentId: 'h1' })
  await call($, { tool: 'Read', tool_use_id: 'c', file_path: '/work/c.ts', agentId: 'h2' })
  await call($, { tool: 'TodoWrite', todos: [{ content: 'Helper list', status: 'in_progress' }], agentId: 'h1' })
  await stop($, [{ id: 'h2', type: 'subagent', status: 'running', description: 'Check the docs' }])
  await startTurn($)
  await say($, 'Let me read the parser.', { agentId: 'h1' })
  expect(actions(now())).toEqual([['Helper: Map the parser', 'running'], ['Helper: Check the docs', 'running']])
  expect(now().actions[0]?.helperCalls).toBe(1)
  await endTurn($, 'The parser has two entry points. Shall I go on?', { agentId: 'h1' })
  await endTurn($, '', { agentId: 'h2', reason: 'aborted' })
  expect(actions(now())).toEqual([['Helper: Map the parser', 'passed'], ['Helper: Check the docs', 'stopped']])
  expect(JSON.stringify(now())).not.toContain('Helper list')
  expect(now().question).toBe('')
  expect(now().now.sentence).toBe('')
})

test('a helper that never reports its end stops once nothing left running could own it', async ($, on) => {
  const now = kept(on, { Agent: { result: { status: 'async_launched', agentId: 'h1' }, text: 'started' } })
  await call($, { tool: 'Agent', tool_use_id: 'a', description: 'Map the parser', prompt: 'x' })
  await call($, { tool: 'Read', tool_use_id: 'b', file_path: '/work/b.ts', agentId: 'h2' })
  await stop($)
  await stop($, [{ id: 'h1', type: 'subagent', status: 'running', description: 'Map the parser' }])
  await stop($, [{ id: 'w1', type: 'workflow', status: 'running', description: 'Check each page' }])
  expect(now().actions.map(action => action.outcome)).toEqual(['running', 'running'])
  await stop($, [{ id: 's1', type: 'shell', status: 'running', description: 'Serve the page', command: 'npm start' }])
  expect(now().actions.map(action => action.outcome)).toEqual(['stopped', 'stopped'])
  await call($, { tool: 'Read', tool_use_id: 'c', file_path: '/work/c.ts', agentId: 'h2' })
  expect(now().actions.map(action => action.outcome)).toEqual(['stopped', 'running'])
})

test('a background task that repeats its command or looks like a secret names no helper', async ($, on) => {
  const now = kept(on)
  const background_tasks = [
    { id: 'h1', description: 'curl -H Zq7canary example.com', command: 'curl -H Zq7canary example.com' },
    { id: 'h2', description: 'Log in as bob with pin Zq7canary' },
  ]
  for (const { id } of background_tasks) await call($, { tool: 'Read', tool_use_id: id, file_path: '/work/b.ts', agentId: id })
  await stop($, background_tasks)
  expect(actions(now())).toEqual([['Helper at work', 'running'], ['Helper at work', 'running']])
})

test('an interrupted turn is recorded as interrupted, and the end of the session empties the record', async ($, on) => {
  const now = kept(on)
  await bash($, 'a', 'make')
  await endTurn($, 'Shall I go on?', { reason: 'aborted' })
  expect(now().question).toBe('')
  await $.turn.start({ text: '', turnId: 'u', agentId: 'h1' } as never)
  expect(now().ending).toBe('interrupted')
  await startTurn($)
  expect(now().ending).toBe('none')
  await $.session.end({ reason: 'clear', sessionId: 's' } as never)
  expect(now()).toEqual(EMPTY_JOURNAL)
})

test('turning the strip off and on keeps the record', async ($, on) => {
  const now = kept(on)
  await plan($, ['Build it', 'in_progress'])
  await $.session.end({ reason: 'unload', sessionId: 's' } as never)
  expect(steps(now())).toEqual([['Build it', 'in_progress']])
})

test('a last step ticked off because the turn reads done is ticked in the record too', async ($, on) => {
  const now = kept(on)
  on('model.classify' as never, ((_: unknown, e: { labels: string[] }) => ({ value: e.labels[0] })) as never)
  const ticked = new Promise<void>(resolve => {
    on('state.set', { key: 'journal' } as never, (async (_: unknown, e: { value: { value: Journal } }, next: (e: unknown) => Promise<unknown>) => {
      const written = await next(e)
      if (e.value.value.steps[0]?.status === 'completed') resolve()
      return written
    }) as never)
  })
  await plan($, ['Build it', 'in_progress'])
  await endTurn($, 'Everything is built.')
  await ticked
  expect(steps(now())).toEqual([['Build it', 'completed']])
})

test('a record kept by an earlier shape is read as empty', async ($, on) => {
  const now = kept(on)
  on('state.get', (_, e, next) => (e.key === 'journal' && now() === EMPTY_JOURNAL ? ({ value: { value: { steps: 'left by an older copy' }, version: 1 } } as never) : next(e)))
  await plan($, ['Build it', 'in_progress'])
  expect(steps(now())).toEqual([['Build it', 'in_progress']])
})

test('a plan kept by an earlier copy keeps the place and the id of each step', async ($, on) => {
  const old = ['', 'Build it', 'Ship it'].map((content, index) => ({ id: String(index + 1), content, status: 'pending' }))
  const now = kept(on)
  on('state.get', async (_, e, next) => {
    const held = await next(e)
    const isUnwritten = (held as { value: { version: number } }).value.version === 0
    return e.key === 'state' && isUnwritten ? ({ value: { value: { value: { steps: old, ask: '', isStopped: false }, shape: 'state-1' }, version: 0 } } as never) : held
  })
  on('session.start', () => ({ cwd: '/work' }))
  await $.session.start({ cwd: '/work', surface: 'terminal', isInteractive: true } as never)
  await call($, { tool: 'mcp__ccd_turn__update_plan', done: [2] })
  await call($, { tool: 'TaskUpdate', taskId: '3', status: 'in_progress' })
  await call($, { tool: 'TaskUpdate', taskId: '1', status: 'in_progress' })
  expect(steps(now())).toEqual([['', 'pending'], ['Build it', 'completed'], ['Ship it', 'in_progress']])
})

test('a secret never reaches the kept record', async ($, on) => {
  const all: Journal[] = []
  const now = kept(on, {}, all)
  await prompt($, 'Use password=Zq7canary to log in please')
  await say($, 'The login works with password=Zq7canary now. Let me use password=Zq7canary again.')
  await bash($, 'a', 'deploy --password Zq7canary')
  await plan($, ['log in with password=Zq7canary', 'in_progress'])
  await endTurn($, 'Shall I keep password=Zq7canary?')
  await call($, { tool: 'Read', tool_use_id: 'b', file_path: '/work/b.ts', agentId: 'h1' })
  await stop($, [{ id: 'h1', description: `${'Check '.repeat(12)}https://bob:Zq7canary@example.com` }])
  expect(now().request).toBe('Use password=[hidden] to log in please')
  expect(now().steps.length).toBeGreaterThan(0)
  expect(JSON.stringify(all)).not.toContain('Zq7')
})
