import { expect, test } from 'claude-code/testing'

import { CLOSED } from './drill.ts'
import { stepDetail } from './draw.tsx'
import type { Scene, Table } from './draw.tsx'
import { samePhrase } from './plain.ts'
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

test('samePhrase matches gerund, article, punctuation, and step-prefix variants without matching distinct phrases', () => {
  expect(samePhrase('Building page', 'Build page')).toBe(true)
  expect(samePhrase('Build the page', 'Build page')).toBe(true)
  expect(samePhrase('Building the page.', 'Build page')).toBe(true)
  expect(samePhrase('Finding bug', 'Find bug')).toBe(true)
  expect(samePhrase('Fixing signup form on phones', 'Fix the signup form on phones')).toBe(true)
  expect(samePhrase('Step 1: Build the page', 'Build page')).toBe(true)
  expect(samePhrase('Building and testing the page', 'Build and test page')).toBe(true)
  expect(samePhrase('Running checkout tests', 'Build & test')).toBe(false)
  expect(samePhrase('Finding bug in signup form', 'Find bug')).toBe(false)
  expect(samePhrase('Build the page', 'Ship the checkout page')).toBe(false)
  expect(samePhrase('', '')).toBe(false)
})

test('stepDetail omits Learned when it restates the step title or move label across articles and gerunds', () => {
  const step: StepView = {
    id: 'todo:1',
    title: 'Build the page',
    status: 'in_progress',
    learned: 'Building the page.',
    actions: [],
  }
  expect(textsOf(stepDetail(table, scene, step, 10, false, 'Build page')?.node)).toEqual([{ text: 'Nothing yet', bold: false }])
})
