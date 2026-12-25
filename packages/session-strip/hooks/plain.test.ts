import { expect, test } from 'claude-code/testing'

import { bigPicture, closingQuestion, doing, fewWords, finding, intention, requestWords, shortRequest } from './plain.ts'

const LIMIT = 130

const INTENTIONS: Record<string, string> = {
  "I'll run the tests to check the fix.": 'Running the tests to check the fix.',
  'Let me check the config:': 'Checking the config.',
  "Now I'll read the parser and fix the bug.": 'Reading the parser and fixing the bug.',
  'Ok, let me quickly look at the build.': 'Looking at the build.',
  "I'm updating the notes so the next run is clear.": 'Updating the notes so the next run is clear.',
  'The build fails. I will commit the change.': 'Committing the change.',
  'Next, write the summary.': 'Writing the summary.',
  'Let me debug the parser.': 'Debugging the parser.',
  'Let me format the notes.': 'Formatting the notes.',
  "I'll reset the cache.": 'Resetting the cache.',
  'I will rerun the build.': 'Rerunning the build.',
  "I'm going to run the tests.": 'Running the tests.',
  'Let me know if you want more.': '',
  'The build fails because the lock file is stale.': '',
  'Should I run it again?': '',
  'I will not delete the branch.': '',
  "I'll never push to main.": '',
  "I'll carefully check the config.": 'Checking the config.',
  'I will instead read the log.': 'Reading the log.',
  "I'll apply the patch.": 'Applying the patch.',
  "I'll of course check the config.": 'Checking the config.',
  'I will no longer use the cache.': '',
  'I will in a moment check the config.': '',
  "I'll need the log first.": '',
  'Let me bring the notes.': 'Bringing the notes.',
  "I'll stop here.": '',
  "I'm willing to try it.": '',
  'So build time is long.': '',
  'First run failed on the lock file.': '',
  'Let me start by reading the log.': 'Reading the log.',
  "I'll patch the parser.": 'Patching the parser.',
  "I'll skip the slow test.": 'Skipping the slow test.',
  "I'll update the docs and test files.": 'Updating the docs.',
  "I'll read the log and then fix the bug.": 'Reading the log and then fixing the bug.',
  "I'll run the tests and commit.": 'Running the tests and committing.',
}

for (const [said, understood] of Object.entries(INTENTIONS)) {
  test(`what the agent says becomes what it is doing: ${said}`, () => {
    expect(intention(said, LIMIT)).toBe(understood)
  })
}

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

test('a finding is a statement, never a plan', () => {
  expect(finding("Let me read the whole log. The cookie expires too early. I'll fix it.", LIMIT)).toBe('The cookie expires too early.')
  expect(finding("I'm hoping this helps you. The cookie expires too early.", LIMIT)).toBe('The cookie expires too early.')
})

test('the last of two plans is the one under way', () => {
  expect(intention('I will read the log. Then I will fix the bug.', LIMIT)).toBe('Fixing the bug.')
})

test('a question at the end of a long answer is still found', () => {
  expect(closingQuestion(`${'One more line of work.\n'.repeat(1000)}Which one should I ship?`, LIMIT)).toBe('Which one should I ship?')
})

test('a closing question is found, and a question that was answered earlier is not', () => {
  expect(closingQuestion('Both ways work.\n\nWhich one should I **ship**?', LIMIT)).toBe('Which one should I ship?')
  expect(closingQuestion(`Why did it fail? ${'It was the lock file. '.repeat(8)}`, LIMIT)).toBe('')
  expect(closingQuestion('```sql\nselect ?\n```\nAll done.', LIMIT)).toBe('')
})

test('a secret never reaches a sentence, and a speaker label is dropped', () => {
  const said = 'Me: the **password** is FAKE-not-a-secret-0000 for now.'
  for (const read of [finding(said, LIMIT), closingQuestion(`${said}\nShip it?`, LIMIT), intention(`I'll set password=FAKE-not-a-secret-0000.`, LIMIT)]) expect(read).not.toContain('FAKE')
  expect(finding('Worker: the cookie expires too early.', LIMIT)).toBe('The cookie expires too early.')
})

test('a secret whose name holds marks and opens long before the closing question stays hidden', () => {
  for (const opening of ['The pass**word** is\n', 'pass**word**: |\n', '`pass`word: "open\n'])
    expect(closingQuestion(`${opening}${'One more line of work.\n'.repeat(1000)}FAKE-not-a-secret-0000?`, LIMIT)).not.toContain('FAKE')
})

test('the words after a slash command are the request', () => {
  expect(requestWords('/careful-mode the login page for bugs', true)).toBe('the login page for bugs')
  expect(requestWords('/careful-mode fix login', true)).toBe('please fix login')
  expect(requestWords('/fix the signup form', true)).toBe('fix the signup form')
  expect(requestWords('/tools:fix the signup form', true)).toBe('fix the signup form')
  expect(requestWords('/status now', true)).toBe('Run /status now')
  expect(requestWords('/review', true)).toBe('Run /review')
  expect(requestWords('/home/me/notes.md is out of date', false)).toBe('/home/me/notes.md is out of date')
})

test('a secret is hidden before the words around it are cut away', () => {
  const said = 'log in with password FAKE-not-a-secret-0000 now'
  expect(requestWords('/set-password FAKE-not-a-secret-0000 for the site now', true)).toBe('[hidden] for the site now')
  for (const read of [requestWords(said, false), doing(said), fewWords(said, 5), bigPicture(said, 5)]) expect(read).not.toContain('FAKE')
})

test('a closing question skips an offer of help at the end', () => {
  expect(closingQuestion('Which color do you want? Is there anything else I can help you with?', LIMIT)).toBe('Which color do you want?')
  expect(closingQuestion('All done. Would you like me to help with anything else?', LIMIT)).toBe('')
})

test('verb-led chat never becomes a request headline', () => {
  for (const chat of [
    'Take a look at that.',
    'Take a quick look at this.',
    'Try the other way.',
    'Try another approach.',
    'Pick a better one.',
    'Check the second one.',
    'Read my previous message.',
    'Read the message above.',
  ]) {
    expect(shortRequest(chat, 8)).toBe('')
  }
})
