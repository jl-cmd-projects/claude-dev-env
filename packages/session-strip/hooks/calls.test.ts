import { expect, test } from 'claude-code/testing'

import { REASON_LIMIT, kindAtEnd, kindAtStart, labelOf, placeOf, planChange, questionOf, reasonOf } from './calls.ts'
import type { ToolCall } from './calls.ts'
import { HIDDEN } from './redact.ts'

const FAKE = 'FAKE-not-a-secret-0000'
const ASSIGNED = `password=${FAKE}`

const NAMES: readonly [string, Record<string, unknown>, string, string][] = [
  ['a read', { tool: 'Read', file_path: '/repo/src/login.ts' }, 'Read login.ts', 'src folder'],
  ['a test run', { tool: 'Bash', command: 'npm test', description: 'Run the tests' }, 'Run the tests', 'Tests'],
  ['a connected tool', { tool: 'mcp__notes__add_note' }, 'add note', 'notes'],
]

for (const [what, call, name, place] of NAMES) {
  test(`${what} gets a name and a place`, () => {
    expect(labelOf(call)).toBe(name)
    expect(placeOf(call)).toBe(place)
  })
}

const KINDS: readonly [string, ToolCall, string, string, string][] = [
  ['a command', { tool: 'Bash', command: 'ls' }, 'run', 'look', 'run'],
  ['a connected tool', { tool: 'mcp__notes__add_note' }, 'run', 'look', 'run'],
  ['a read', { tool: 'Read', file_path: '/repo/a.ts' }, 'look', 'look', 'look'],
  ['an edit', { tool: 'Edit', file_path: '/repo/a.ts' }, 'change', 'change', 'change'],
  ['a helper', { tool: 'Agent', description: 'Survey' }, 'helper', 'helper', 'helper'],
]

for (const [what, call, atStart, afterReadOnly, afterOrdinary] of KINDS) {
  test(`${what} has its kind at the start and at the end`, () => {
    expect([kindAtStart(call), kindAtEnd(call, { isReadOnly: true }), kindAtEnd(call, {})]).toEqual([atStart, afterReadOnly, afterOrdinary])
  })
}

test('every name that carries text from the agent passes through the hider', () => {
  const planned = planChange({ tool: 'TodoWrite', todos: [{ content: ASSIGNED, status: 'pending' }] }, {})
  const changed = planChange({ tool: 'TaskUpdate', taskId: '1', subject: ASSIGNED }, {})
  const added = planChange({ tool: 'TaskCreate' }, { result: { task: { id: '1', subject: ASSIGNED } } })
  const shown = [
    labelOf({ tool: 'Agent', description: ASSIGNED }),
    labelOf({ tool: 'Skill', skill: ASSIGNED }),
    labelOf({ tool: 'Read', file_path: `/repo/${ASSIGNED}` }),
    placeOf({ tool: 'Read', file_path: `/repo/${ASSIGNED} old/notes` }),
    questionOf({ tool: 'AskUserQuestion', questions: [{ question: ASSIGNED }] }),
    JSON.stringify([planned, changed, added]),
  ]
  for (const name of shown) {
    expect(name).toContain(HIDDEN)
    expect(name).not.toContain(FAKE)
  }
})

const UNSAFE: readonly [string, string, string][] = [
  ['holds its command', 'Run curl -H Zq7canary example.com now', 'curl -H Zq7canary example.com'],
  ['is part of its command', 'Zq7canary example', 'deploy Zq7canary example.com'],
  ['looks like a secret', 'Log in as bob with pin Zq7canary', 'login.sh'],
]

for (const [what, description, command] of UNSAFE) {
  test(`a description that ${what} never names the action`, () => {
    expect(labelOf({ tool: 'Bash', command, description })).toBe('Run a command')
  })
}

test('a name leaves out what an unclosed terminal code hides', () => {
  const description = 'Check it \u001b]0;-H Zq7canary'
  expect(labelOf({ tool: 'Bash', command: 'curl -H Zq7canary example.com', description })).toBe('Check it')
})

test('a helper whose description looks like a secret is not named by it', () => {
  expect(labelOf({ tool: 'Agent', description: 'Log in as bob with pin Zq7canary' })).toBe(`Helper: ${HIDDEN}`)
})

for (const slash of ['/', '\\']) {
  test(`a secret that holds ${slash} is hidden before the path is cut`, () => {
    const file_path = ['', 'repo', 'password=ab', FAKE].join(slash)
    expect(labelOf({ tool: 'Read', file_path })).toBe(`Read password=${HIDDEN}`)
    expect(placeOf({ tool: 'Read', file_path: `${file_path}${slash}notes` })).toBe('repo folder')
  })
}

test('a folder named after a secret word keeps its name', () => {
  const call = { tool: 'Read', file_path: '/repo/tokens/refresh.ts' }
  expect(labelOf(call)).toBe('Read refresh.ts')
  expect(placeOf(call)).toBe('tokens folder')
})

test('a secret is hidden before a name is cut to its first line or loses its marks', () => {
  const generated = 'a1'.repeat(12)
  expect(labelOf({ tool: 'Agent', description: `${FAKE}\n-----END PRIVATE KEY-----` })).toBe(`Helper: ${HIDDEN}`)
  expect(labelOf({ tool: `mcp__notes__key_${generated}` })).not.toContain(generated)
  expect(placeOf({ tool: `mcp__key_${generated}__add_note` })).not.toContain(generated.slice(0, 8))
})

test('reasonOf extracts redacted clipped failure snippets only for failed answers', () => {
  expect(REASON_LIMIT).toBe(80)
  expect(reasonOf({ result: {}, text: 'ok' })).toBe('')
  expect(reasonOf({ isError: true, text: '[Request interrupted by user for tool use]' })).toBe('')
  expect(reasonOf({ deny: `Denied with ${ASSIGNED}`, text: 'ignored', isError: true })).toBe(`Denied with password=${HIDDEN}`)
  expect(reasonOf({ isError: true, text: '\u001b[31m\u001b[0m\n  \u001b]0;win\u0007Exit code 1: bad build  \nsecond line' })).toBe('Exit code 1: bad build')
  expect(reasonOf({ isError: true, text: '   \n  ', result: { error: `Error: ${ASSIGNED}\nstack` } })).toBe(`Error: password=${HIDDEN}`)
  expect(reasonOf({ isError: true, result: { stderr: '\n  fatal: missing branch  \n' } })).toBe('fatal: missing branch')
  const clipped = reasonOf({ isError: true, text: 'a'.repeat(120) })
  expect([...clipped].length).toBe(REASON_LIMIT)
  expect(clipped.endsWith('…')).toBe(true)
  expect(reasonOf({ isError: true, text: `prefix ${ASSIGNED}` })).not.toContain(FAKE)
})
