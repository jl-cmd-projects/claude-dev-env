import type { On } from 'claude-code'
import { expect, test } from 'claude-code/testing'
import type { Engine } from 'claude-code/testing'

import type { Journal } from '../types'

const FAKE = 'FAKE-not-a-secret-0000'

function kept(on: On): () => string[] {
  let last = ''
  on('state.set', (_, e, next) => {
    if (e.key === 'journal') last = JSON.stringify((e.value as { value: Journal }).value)
    return next(e)
  })
  on('turn.complete', () => ({ text: '' }))
  on('agent.spawn', (_, e) => ({ model: 'haiku', agentId: e.description === 'Refused' ? undefined : `agent-of-${e.tool_use_id}` }) as never)
  return () => {
    expect(last).not.toContain(FAKE)
    return (JSON.parse(last) as Journal).actions.map(action => `${action.label}, ${action.outcome}, ${action.helperCalls} calls`)
  }
}

const call = ($: Engine, input: Record<string, unknown>) => $.tool.call(input as never)
const spawn = ($: Engine, id: string, description: string) => $.agent.spawn({ tool_use_id: id, prompt: 'x', description, subagentType: 'Explore' } as never)
const reports = ($: Engine, agentId: string, reason = 'answer') => $.turn.complete({ answer: 'Found it.', reason, agentId } as never)
const wake = ($: Engine, id: string, description: string) => $.agent.spawn({ tool_use_id: id, prompt: 'x', description, subagentType: 'Explore', resume: {} } as never)

test("a helper run in place never counts its calls as the agent's own", async ($, on) => {
  const actions = kept(on)
  on('tool.call', async (_, e) => {
    if (e.tool !== 'Agent') return { result: {} }
    await spawn($, 'survey', 'Survey the parser')
    for (const file of ['a.ts', 'b.ts']) await call($, { tool: 'Read', tool_use_id: file, file_path: `/work/${file}`, agentId: 'agent-of-survey' })
    expect(actions()).toEqual(['Read own.ts, passed, 0 calls', 'Helper: Survey the parser, running, 2 calls'])
    await reports($, 'agent-of-survey')
    return { result: { status: 'completed' } }
  })
  await call($, { tool: 'Read', tool_use_id: 'own', file_path: '/work/own.ts' })
  await call($, { tool: 'Agent', tool_use_id: 'survey', description: 'Survey the parser', prompt: 'x' })
  expect(actions()).toEqual(['Read own.ts, passed, 0 calls', 'Helper: Survey the parser, passed, 2 calls'])
})

for (const [first, second] of [['one', 'two'], ['two', 'one']] as const)
  test('two helpers each keep their own calls, whichever reports first', async ($, on) => {
    const actions = kept(on)
    on('tool.call', async (_, e) => {
      if (e.tool !== 'Agent') return { result: {} }
      await spawn($, e.tool_use_id, `Survey ${e.tool_use_id}`)
      return { result: { status: 'async_launched', agentId: `agent-of-${e.tool_use_id}` } }
    })
    await Promise.all(['one', 'two'].map(id => call($, { tool: 'Agent', tool_use_id: id, description: `Survey ${id}`, prompt: 'x' })))
    for (const [at, id] of ['two', 'one', 'two'].entries()) await call($, { tool: 'Read', tool_use_id: `read-${at}`, file_path: '/work/a.ts', agentId: `agent-of-${id}` })
    const both = (outcomes: Record<string, string>) => [`Helper: Survey one, ${outcomes['one']}, 1 calls`, `Helper: Survey two, ${outcomes['two']}, 2 calls`]
    expect(actions().toSorted()).toEqual(both({ one: 'running', two: 'running' }))
    await reports($, `agent-of-${first}`)
    expect(actions().toSorted()).toEqual(both({ [first]: 'passed', [second]: 'running' }))
    await reports($, `agent-of-${second}`)
    expect(actions().toSorted()).toEqual(both({ one: 'passed', two: 'passed' }))
  })

test('a helper woken by a message keeps its own name and calls', async ($, on) => {
  const actions = kept(on)
  on('tool.call', async (_, e) => {
    if (e.tool === 'SendMessage') await wake($, 'survey', 'Survey the parser')
    return { result: {} }
  })
  await call($, { tool: 'SendMessage', tool_use_id: 'survey', to: 'agent-of-survey', message: 'Look again' })
  await call($, { tool: 'Read', tool_use_id: 'read', file_path: '/work/a.ts', agentId: 'agent-of-survey' })
  expect(actions()).toEqual(['SendMessage, passed, 0 calls', 'Helper: Survey the parser, running, 1 calls'])
  await reports($, 'agent-of-survey')
  expect(actions()).toEqual(['SendMessage, passed, 0 calls', 'Helper: Survey the parser, passed, 1 calls'])
  await call($, { tool: 'SendMessage', tool_use_id: 'survey', to: 'agent-of-survey', message: 'Once more' })
  expect(actions()).toContain('Helper: Survey the parser, running, 1 calls')
})

test('a stopped helper runs again when it is woken, then passes', async ($, on) => {
  const actions = kept(on)
  await spawn($, 'survey', 'Survey the parser')
  await reports($, 'agent-of-survey', 'aborted')
  expect(actions()).toEqual(['Helper: Survey the parser, stopped, 0 calls'])
  await wake($, 'survey', 'Survey the parser')
  expect(actions()).toEqual(['Helper: Survey the parser, running, 0 calls'])
  await reports($, 'agent-of-survey')
  expect(actions()).toEqual(['Helper: Survey the parser, passed, 0 calls'])
})

test('a helper first seen by its call takes its name when it is woken', async ($, on) => {
  const actions = kept(on)
  on('tool.call', () => ({ result: {} }))
  await call($, { tool: 'Read', tool_use_id: 'read', file_path: '/work/a.ts', agentId: 'agent-of-survey' })
  expect(actions()).toEqual(['Helper at work, running, 1 calls'])
  await wake($, 'survey', 'Survey the parser')
  expect(actions()).toEqual(['Helper: Survey the parser, running, 1 calls'])
})

test("a helper's own helper counts under the helper that started it", async ($, on) => {
  const actions = kept(on)
  on('tool.call', () => ({ result: {} }))
  await spawn($, 'outer', 'Survey the parser')
  await $.agent.spawn({ tool_use_id: 'inner', prompt: 'x', description: 'Read one file', subagentType: 'Explore', parentAgentId: 'agent-of-outer' } as never)
  await call($, { tool: 'Read', tool_use_id: 'read', file_path: '/work/a.ts', agentId: 'agent-of-inner' })
  expect(actions()).toEqual(['Helper: Survey the parser, running, 1 calls'])
})

test('a helper started outside any call is named by its task, unless the name looks secret or it never started', async ($, on) => {
  const actions = kept(on)
  await spawn($, 'a', 'Split the branch')
  await spawn($, 'b', `password=${FAKE}`)
  await spawn($, 'c', 'Refused')
  expect(actions()).toEqual(['Helper: Split the branch, running, 0 calls', 'Helper at work, running, 0 calls'])
})
