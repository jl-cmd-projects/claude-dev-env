import { expect, test } from 'claude-code/testing'

import type { Action } from '../types'
import { CLOSED, drillFrom, foldRun, pressAction, pressMove, pressPart, pressRun, pressStep, showOlder } from './drill.ts'
import { newest, partsOf, runsOf } from './ribbon.ts'

const acted = (id: string, kind: Action['kind'], place = 'Command line', label = `${kind} ${id}`, outcome: Action['outcome'] = 'passed'): Action =>
  ({ id, stepId: 's', kind, place, label, outcome }) as Action
const ids = (actions: readonly Action[]): string => actions.map(action => action.id).join('')

test('actions of one kind in a row stack, but a failure and every helper stand alone', () => {
  const actions = [acted('a', 'look'), acted('b', 'look'), acted('c', 'look', 'x', 'c', 'failed'), acted('d', 'look'), acted('e', 'helper'), acted('f', 'helper')]
  expect(runsOf(actions).map(ids)).toEqual(['ab', 'c', 'd', 'e', 'f'])
  expect(runsOf([])).toEqual([])
})

test('parts gather the actions of one place, keep every command on its own, and name the place in plain words', () => {
  const actions = [acted('a', 'look', 'login folder'), acted('b', 'change', 'login folder'), acted('c', 'look', 'login folder'), acted('d', 'run'), acted('e', 'run')]
  const parts = partsOf(actions)
  expect(parts.map(part => ids(part.actions))).toEqual(['ac', 'b', 'd', 'e'])
  expect(parts.map(part => part.label)).toEqual(['Read login', 'change b', 'run d', 'run e'])
})

test('only the newest actions show, and a pressed one never drops out', () => {
  const all = [1, 2, 3, 4, 5]
  expect(newest(all, 2, () => false)).toEqual([4, 5])
  expect(newest(all, 2, each => each === 2)).toEqual([2, 3, 4, 5])
  expect(newest(all, 2, each => each === 5)).toEqual([4, 5])
  expect(newest(all, 9, () => false)).toEqual(all)
})

test('a second press on a dot hides its words, and opening another move starts clean', () => {
  const open = pressMove('0')(CLOSED)
  const once = pressAction('x')(open)
  expect(once).toEqual({ ...open, actionId: 'x' })
  expect(pressAction('x')(once)).toEqual(open)
  expect(pressAction('y')(once)).toEqual({ ...open, actionId: 'y' })
  expect(pressMove('1')(once)).toEqual({ ...CLOSED, moveId: '1' })
})

test('a second press hides a step or a part, folding drops only its own pressed dot, and an earlier save reads closed', () => {
  const open = pressMove('0')(CLOSED)
  for (const press of [pressStep, pressPart]) {
    const once = press('x')(open)
    expect(once).not.toEqual(open)
    expect(press('x')(once)).toEqual(open)
    expect(pressMove('1')(once)).toEqual({ ...CLOSED, moveId: '1' })
  }
  expect(foldRun(['b'])(pressAction('b')(pressRun('a')(open)))).toEqual(open)
  expect(foldRun(['b'])(pressAction('z')(pressRun('a')(open)))).toEqual({ ...open, actionId: 'z' })
  const earlier = drillFrom({ moveId: '0', actionId: '', pages: 2 })
  expect(earlier).toEqual({ ...CLOSED, moveId: '0', pages: 2 })
  expect(showOlder(earlier).dotPages).toBe(2)
})
