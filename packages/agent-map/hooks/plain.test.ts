import { expect, test } from 'claude-code/testing'

import { closingQuestion } from './plain'

const LIMIT = 130

test('a closing question is found, and a question that was answered earlier is not', () => {
  expect(closingQuestion('Both ways work.\n\nWhich one should I **ship**?', LIMIT)).toBe('Which one should I ship?')
  expect(closingQuestion(`Why did it fail? ${'It was the lock file. '.repeat(8)}`, LIMIT)).toBe('')
  expect(closingQuestion('```sql\nselect ?\n```\nAll done.', LIMIT)).toBe('')
})
