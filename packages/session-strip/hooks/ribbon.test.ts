import { expect, test } from 'claude-code/testing'

import { CLOSED, isOpen, pressAction, pressMove } from './drill.ts'
import { DOTS_SHOWN, newest } from './ribbon.ts'

test('only the newest actions show, and a pressed one never drops out or exceeds the cap', () => {
  const all = [1, 2, 3, 4, 5]
  expect(newest(all, 2, () => false)).toEqual([4, 5])
  expect(newest(all, 2, each => each === 2)).toEqual([2, 5])
  expect(newest(all, 2, each => each === 5)).toEqual([4, 5])
  expect(newest(all, 1, each => each === 2)).toEqual([2])
  expect(newest(all, 0, each => each === 2)).toEqual([])
  expect(newest(all, 9, () => false)).toEqual(all)
  const many = Array.from({ length: 30 }, (_, index) => index)
  const capped = newest(many, DOTS_SHOWN, each => each === 0)
  expect(capped.length).toBe(DOTS_SHOWN)
  expect(capped[0]).toBe(0)
  expect(capped[1]).toBe(7)
  expect(capped.at(-1)).toBe(29)
})

test('a second press on a dot hides its words, and opening another move starts clean', () => {
  const open = pressMove('0')(CLOSED)
  const once = pressAction('x')(open)
  expect(once).toEqual({ ...open, actionId: 'x' })
  expect(pressAction('x')(once)).toEqual(open)
  expect(pressAction('y')(once)).toEqual({ ...open, actionId: 'y' })
  expect(pressMove('1')(once)).toEqual({ ...CLOSED, moveId: '1' })
})

test('a planned move stays open across label changes, while an unplanned move closes when a plan arrives', () => {
  const unplanned = pressMove('1', false)(CLOSED)
  expect(isOpen(unplanned, '1', false)).toBe(true)
  expect(isOpen(unplanned, '1', true)).toBe(false)
  const planned = pressMove('0', true)(CLOSED)
  expect(isOpen(planned, '0', true)).toBe(true)
  expect(isOpen(planned, '0', false)).toBe(false)
})
