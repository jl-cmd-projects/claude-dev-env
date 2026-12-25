import assert from 'node:assert/strict'
import { describe, test } from 'node:test'

import { sleep, until } from './session.mjs'
import { bash, calls, says, stage, todos } from './stage.mjs'

const isForWords = request => JSON.stringify(request).includes('Steps to label')
const wordQuestions = set => set.model.asked.filter(isForWords)
const FIRST = 'Rebuild the checkout page. #go'
const NEXT = 'Now fix the signup form. #next'
const SOON_MS = 8_000

async function nextTurnTakes(set) {
  const from = Date.now()
  await set.session.ask(NEXT)
  return Date.now() - from
}

describe('live words from the small model', { concurrency: 4 }, () => {
  test('a question for plain words that is never answered does not hold up the next message', async t => {
    const answers = { held: null }
    const set = await stage(t, { side: request => (isForWords(request) ? answers.held : { text: '{}' }) })
    answers.held = set.held().reply
    set.model.script('#go', [calls(bash('sleep 4', 'Build the page')), says('The page is rebuilt.')])
    set.model.script('#next', [says('The form is fixed.')])
    await set.session.ask(FIRST)
    assert.equal(wordQuestions(set).length, 1)
    const took = await nextTurnTakes(set)
    assert.ok(took < SOON_MS, `the next turn took ${took} ms`)
  })

  test('a failed question for plain words leaves the turn and the row alone', async t => {
    const set = await stage(t, { side: request => (isForWords(request) ? { status: 500 } : { text: '{}' }) })
    const stop = set.held()
    set.model.script('#go', [calls(bash('sleep 4', 'Build the page')), stop.reply])
    set.session.say(FIRST)
    await until('a failed question', () => wordQuestions(set).length > 0)
    await sleep(500)
    assert.match(await set.session.row({ isWorking: true }), /I am working/)
    stop.open()
    await set.session.turnEnds(1)
  })

  test('a finished step is worded soon even while a slower question waits', async t => {
    const set = await stage(t, { side: request => ({ text: isForWords(request) ? '{"adds":"","moves":[],"now":"","steps":[],"learned":"","group":"","isNewGroup":false}' : '{}' }) })
    const plan = done => calls(todos(['Find the bug', done ? 'completed' : 'in_progress'], ['Fix the bug', done ? 'in_progress' : 'pending']))
    const looks = [1, 2, 3, 4, 5].map(at => bash(`echo ${at}`, `Look at part ${at}`))
    const stop = set.held()
    set.model.script('#go', [plan(false), calls(bash('sleep 4', 'Open the page')), calls(...looks), calls(bash('sleep 2', 'Wait for the page')), plan(true), stop.reply])
    set.session.say(FIRST)
    await until('the question about the finished step', () => wordQuestions(set).some(request => JSON.stringify(request).includes('Just finished: Find the bug')), 40_000)
    stop.open()
    await set.session.turnEnds(1)
  })
})
