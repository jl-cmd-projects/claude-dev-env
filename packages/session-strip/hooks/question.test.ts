import { expect, test } from 'claude-code/testing'

import { asksBack, questionIn } from './strip.ts'

const CHOICES = ['Red', 'Orange', 'Green', 'Blue', 'Violet'].map(each => `- ${each}`)
const report = (...ending: string[]): string => ['Which color should I use?', '', ...CHOICES, ...ending].join('\n')

test('a question above its choices is found, whatever closing line leaves the choice open', () => {
  const endings = ['I would suggest blue.', "I'd go with blue.", 'I\u2019d pick blue.', 'I lean toward blue.', '**My recommendation:** blue.', 'My recommendation is blue.', 'Reply with a number.', 'Pick one.']
  expect(questionIn(report())).toBe('Which color should I use?')
  for (const ending of endings) expect(questionIn(report('', ending))).toBe('Which color should I use?')
  for (const ending of ['I used blue.', 'I had to choose one, so I used blue.']) expect(questionIn(report('', ending))).toBe('')
})

test('an offer of help alone asks nothing', () => {
  expect(questionIn('Two plus two is four. Anything else I can help with?')).toBe('')
})

test('a long question is shortened in the middle', () => {
  const long = 'I found forty-seven old product descriptions in the shop that still name the warranty we ended last spring, so should I rewrite them all or leave them alone?'
  expect(questionIn(long)).toMatch(/^I found .*… .*rewrite them all or leave them alone\?$/)
})

test('a question in bold above its choices is found', () => {
  for (const asked of ['Which color should I use?', 'How should I handle the old orders?', 'Should I merge it now?', 'Which one do you want?']) {
    expect(questionIn([`**${asked}**`, '', ...CHOICES].join('\n'))).toBe(asked)
  }
})

test('a heading of a finished report asks nothing', () => {
  for (const heading of ['**Which pages are covered?**', '**What do you need to do?**', '**When should I use it?**', '## Which one should I pick?', 'Which pages are covered?', 'What do you need to do?', '**Do you need an account?**']) {
    expect(questionIn(['Every test passes.', '', heading, '', ...CHOICES].join('\n'))).toBe('')
  }
})

test('a question its own line answers asks nothing, and one that introduces its choices still asks', () => {
  for (const line of ['Should we keep the old way in? No, I removed it. These pages used it:', '- Should we keep the old page? No, it is gone.', '| Should we keep the old page? | No |', 'Should we keep it? No, only these used it:', 'Should we keep it? **No**, I removed it, and these pages now use the new one:', 'Should we keep it? — no, these used it:', 'Should we keep it? Not any more, I removed the options:', 'Should we keep it? There were no other options, so I removed these:', 'Should we keep it? The options page covers it, so I moved these there:', 'Should we keep it? ✅', '- Should we keep it?']) {
    expect(questionIn([line, ...CHOICES].join('\n'))).toBe('')
  }
  for (const line of ['Which color should I use? Here are the options:', '**Which color should I use?** Here are the options:', 'Which color should I use? Pick one:', 'Which color should I use? You can choose from:', 'Which color should I use? Pick one of the following:', 'Which color should I use? Here are a few options I found:', 'Which color should I use? The choices are:']) {
    expect(questionIn([line, ...CHOICES].join('\n'))).toContain('Which color should I use?')
  }
})

test('a reply that says the thing is done is an answer', () => {
  for (const reply of ['did it', "Did it. What's next?", 'did the login', 'did it already', 'can you show it only to admins', 'could you remind them two days before', 'why wait?', 'what are you waiting for?', 'do you mind waiting until Monday?', 'can you show me first', 'could you explain that', 'can you remind me on Monday', 'can you tell me only if it fails', 'how Stripe does it', 'what customers want is the price', 'how does Friday sound?', "why can't we show both?", 'when Bob is back?', 'who cares?', 'what changed since last week', "what's wrong with the login", 'what was there before', 'can you tell me why', 'can you show me how?']) expect(asksBack(reply)).toBe(false)
  for (const reply of ['did it work?', 'will it cost anything?', 'did you test it?', 'what changed?', 'what time is it', 'and which day is it', 'how long will it take?', 'which one is the cheapest?']) expect(asksBack(reply)).toBe(true)
})

test('a long question in two parts keeps both', () => {
  const choice = 'Should I merge the pull request now that every check is green and the reviewer has signed it off? Or would you rather look at it yourself first?'
  expect(questionIn(choice)).toMatch(/^Should I merge .*… .*look at it yourself first\?$/)
  const risk = 'Should I delete the old production database and all of its nightly backups from the last two years? It would free 40 GB. Does that sound good to you?'
  expect(questionIn(risk)).toMatch(/^Should I delete the old .*… .*Does that sound good to you\?$/)
})
