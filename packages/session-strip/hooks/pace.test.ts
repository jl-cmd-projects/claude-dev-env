import { expect, test } from 'claude-code/testing'

import { FRESH_PACE, queued, waitBeforeLabel } from './pace.ts'

const SECOND = 1_000
const MINUTE = 60 * SECOND
const DAY = 24 * 60 * MINUTE

function askedTimes(isAnswered: boolean): number[] {
  let pace = FRESH_PACE
  const times: number[] = []
  for (let now = 0; now < DAY; now += 5 * SECOND) {
    pace = queued(pace, `action-${now}`)
    if (waitBeforeLabel(pace, now) !== 0) continue
    times.push(now)
    pace = { ...pace, askedAt: now, asked: pace.asked + 1, batch: [], misses: isAnswered ? 0 : pace.misses + 1 }
  }
  return times
}

test('a day of steady work asks at most once a minute and at most 60 times', () => {
  const times = askedTimes(true)
  expect(times.length).toBe(60)
  expect(times.slice(1).every((time, at) => time - (times[at] ?? 0) >= MINUTE)).toBe(true)
})

test('a model that keeps failing is asked less and less, then never again', () => {
  const times = askedTimes(false)
  expect(times.length).toBe(4)
  expect(times.slice(1).map((time, at) => time - (times[at] ?? 0))).toEqual([2 * MINUTE, 4 * MINUTE, 8 * MINUTE])
})

test('a change waits for its words to settle, and for ten seconds since the last question', () => {
  const changed = { ...FRESH_PACE, milestoneAt: MINUTE }
  expect(waitBeforeLabel(changed, MINUTE)).toBe(1_500)
  expect(waitBeforeLabel({ ...changed, askedAt: MINUTE - SECOND }, MINUTE)).toBe(9 * SECOND)
  expect(waitBeforeLabel({ ...changed, asked: 60 }, 2 * MINUTE)).toBe(null)
})

test('a change whose question failed is asked about again only after a minute, doubled for each failure', () => {
  const failed = { ...FRESH_PACE, milestoneAt: MINUTE, askedAt: MINUTE + SECOND, misses: 1 }
  expect(waitBeforeLabel(failed, MINUTE + SECOND)).toBe(2 * MINUTE)
  expect(waitBeforeLabel({ ...failed, milestoneAt: MINUTE + 2 * SECOND }, MINUTE + 2 * SECOND)).toBe(19 * SECOND)
})

test('actions wait for words only while the model is still asked', () => {
  expect(waitBeforeLabel({ ...FRESH_PACE, batch: ['1', '2', '3', '4'] }, 0)).toBe(null)
  expect(waitBeforeLabel({ ...FRESH_PACE, batch: ['1', '2', '3', '4', '5'] }, 0)).toBe(0)
  for (const spent of [{ ...FRESH_PACE, asked: 60 }, { ...FRESH_PACE, misses: 4 }]) expect(queued(spent, 'one').batch).toEqual([])
})
