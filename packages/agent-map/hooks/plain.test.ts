import { expect, test } from 'claude-code/testing'

import { bigPicture, closingQuestion, doing, fewWords } from './plain'

const LIMIT = 130

const LABELS: readonly [string, number, string][] = [
  ['Make the login test pass', 3, 'Make login test'],
  ['Can you please make my CI 100x simpler without breaking anything?', 6, 'Make CI 100x simpler'],
  ['Running the tests to check the fix.', 6, 'Running tests to check fix'],
  ['Look at the code', 3, 'Look at code'],
  ['Prove', 3, 'Prove'],
]

for (const [said, most, label] of LABELS) {
  test(`a label keeps to its word limit: ${said}`, () => {
    expect(fewWords(said, most)).toBe(label)
  })
}

test('the big picture stops at the first technical word, and says nothing when too little is left', () => {
  expect(bigPicture('Rebuild the login code in src/login.ts', 6)).toBe('Rebuild login code')
  expect(bigPicture('Use TaskCreate to list four tasks', 6)).toBe('')
  expect(bigPicture('Fix add.py so the test passes', 6)).toBe('')
  expect(bigPicture('Publish', 3)).toBe('Publish')
})

test('a name that is not an instruction is never bent into one', () => {
  expect(doing('Read login.ts')).toBe('Reading login.ts')
  expect(doing('npm test')).toBe('')
  expect(doing('Syntax check')).toBe('')
})

test('a closing question is found, and a question that was answered earlier is not', () => {
  expect(closingQuestion('Both ways work.\n\nWhich one should I **ship**?', LIMIT)).toBe('Which one should I ship?')
  expect(closingQuestion(`Why did it fail? ${'It was the lock file. '.repeat(8)}`, LIMIT)).toBe('')
  expect(closingQuestion('```sql\nselect ?\n```\nAll done.', LIMIT)).toBe('')
})
