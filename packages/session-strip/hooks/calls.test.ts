import { expect, test } from 'claude-code/testing'

import { labelOf, placeOf, planChange, questionOf } from './calls.ts'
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

test('every name that carries text from the agent passes through the hider', () => {
  const planned = planChange({ tool: 'TodoWrite', todos: [{ content: ASSIGNED, status: 'pending' }] }, {})
  const changed = planChange({ tool: 'TaskUpdate', taskId: '1', subject: ASSIGNED }, {})
  const added = planChange({ tool: 'TaskCreate' }, { result: { task: { id: '1', subject: ASSIGNED } } })
  const shown = [
    labelOf({ tool: 'Bash', description: ASSIGNED }),
    labelOf({ tool: 'Agent', description: ASSIGNED }),
    labelOf({ tool: 'Skill', skill: ASSIGNED }),
    labelOf({ tool: 'Read', file_path: `/repo/${ASSIGNED}` }),
    placeOf({ tool: 'Read', file_path: `/repo/${ASSIGNED}/notes` }),
    questionOf({ tool: 'AskUserQuestion', questions: [{ question: ASSIGNED }] }),
    JSON.stringify([planned, changed, added]),
  ]
  for (const name of shown) {
    expect(name).toContain(HIDDEN)
    expect(name).not.toContain(FAKE)
  }
})
