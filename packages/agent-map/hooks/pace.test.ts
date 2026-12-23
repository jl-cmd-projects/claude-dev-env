import { expect, test } from 'claude-code/testing'

import { FRESH_PACE, queued } from './pace'

test('actions queue for labelling only while labels are still asked for', () => {
  expect(queued(FRESH_PACE, 'one').batch).toEqual(['one'])
  for (const spent of [{ ...FRESH_PACE, asked: 60 }, { ...FRESH_PACE, misses: 4 }]) expect(queued(spent, 'one').batch).toEqual([])
})
