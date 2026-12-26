import { expect, test } from 'claude-code/testing'

import { CLOSED } from './drill.ts'
import { stepDetail } from './draw.tsx'
import type { Scene, Table } from './draw.tsx'
import { EMPTY_JOURNAL } from './steps.ts'
import type { StepView } from './view.ts'

type ElementNode = { type: string; props: Record<string, unknown>; children: unknown[] }

const make = (type: string) => (props: Record<string, unknown>) => {
  const { children, ...rest } = props
  return { type, props: rest, children: Array.isArray(children) ? children : children === undefined ? [] : [children] }
}

const table = { Box: make('Box'), Button: make('Button'), Text: make('Text') } as unknown as Table

const scene: Scene = {
  journal: EMPTY_JOURNAL,
  drill: CLOSED,
  isWorking: true,
  isDone: false,
  columns: 80,
  isTerminal: false,
  press: () => async () => undefined,
}

function textsOf(node: unknown): Array<{ text: string; bold: boolean }> {
  if (Array.isArray(node)) return node.flatMap(textsOf)
  if (typeof node !== 'object' || node === null) return []
  const held = node as ElementNode
  if (held.type === 'Text') {
    const text = held.children.filter(child => typeof child === 'string').join('')
    return [{ text, bold: held.props['bold'] === true }]
  }
  return textsOf(held.children)
}

test('stepDetail renders the full bold title only when the header title was truncated', () => {
  const step: StepView = {
    id: 'todo:1',
    title: 'Audit mobile form input validation and verify keyboard focus recovery',
    status: 'in_progress',
    learned: 'The focus ring drops on submit.',
    actions: [],
  }
  const full = stepDetail(table, scene, step, 10, false)
  const truncated = stepDetail(table, scene, step, 10, true)
  expect(textsOf(full?.node)).toEqual([
    { text: 'Learned: The focus ring drops on submit.', bold: false },
    { text: 'Nothing yet', bold: false },
  ])
  expect(textsOf(truncated?.node)).toEqual([
    { text: step.title, bold: true },
    { text: 'Learned: The focus ring drops on submit.', bold: false },
    { text: 'Nothing yet', bold: false },
  ])
})
