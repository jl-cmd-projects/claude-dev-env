import { expect, test } from 'claude-code/testing'

import { CLOSED, pressAction, pressMove } from './drill.ts'
import { newest } from './ribbon.ts'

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
