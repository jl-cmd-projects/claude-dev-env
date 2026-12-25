import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { describe, test } from 'node:test'

import { startModel } from './model.mjs'
import { PLUGIN, cleanups, sandbox, sleep, startSession, until } from './session.mjs'
import { bash, calls, says, stage, todos } from './stage.mjs'
import { hasTmux, startTerminal } from './terminal.mjs'

const isForWords = request => JSON.stringify(request).includes('Steps to label')
const wordQuestions = set => set.model.asked.filter(isForWords)
const FIRST = 'Rebuild the checkout page. #go'
const NEXT = 'Now fix the signup form. #next'
const SOON_MS = 8_000

function askingOnlyOnce(box) {
  const copy = path.join(box.root, 'asks-once')
  fs.cpSync(PLUGIN, copy, { recursive: true, filter: source => path.basename(source) !== 'node_modules' })
  const pace = path.join(copy, 'hooks', 'pace.ts')
  const lowered = fs.readFileSync(pace, 'utf8').replace('LABELS_PER_SESSION = 60', 'LABELS_PER_SESSION = 1')
  assert.match(lowered, /LABELS_PER_SESSION = 1$/m)
  fs.writeFileSync(pace, lowered)
  return copy
}

async function nextTurnTakes(set) {
  const from = Date.now()
  await set.session.ask(NEXT)
  return Date.now() - from
}

describe('live words from the small model', { concurrency: 4 }, () => {
  test('plain words from the small model appear on the strip', async t => {
    const reply = JSON.stringify({
      adds: 'New checkout page',
      moves: [
        { label: 'Inspect checkout', steps: [1] },
        { label: 'Build checkout', steps: [2] },
      ],
      now: 'Rebuilding checkout page',
      steps: [
        { number: 1, label: 'Inspect checkout' },
        { number: 2, label: 'Build checkout' },
      ],
      learned: '',
      group: '',
      isNewGroup: false,
    })
    const set = await stage(t, { side: request => ({ text: isForWords(request) ? reply : '{}' }) })
    const stop = set.held()
    set.model.script('#go', [calls(todos(['Find the bug', 'in_progress'], ['Fix the bug', 'pending'])), calls(bash('sleep 4', 'Build the page')), stop.reply])
    set.session.say(FIRST)
    await set.session.drawn(
      row => row.includes('Rebuilding checkout page') && row.includes('New checkout page') && row.includes('Inspect checkout') && row.includes('Build checkout'),
      { isWorking: true },
      'small model headlines on the strip',
    )
    stop.open()
    await set.session.turnEnds(1)
  })

  test('a question for plain words that is never answered does not hold up the next message', async t => {
    const answers = { held: null }
    const set = await stage(t, { side: request => (isForWords(request) ? answers.held : { text: '{}' }) })
    answers.held = set.held().reply
    set.model.script('#go', [calls(bash('sleep 4', 'Build the page')), says('The page is rebuilt.')])
    set.model.script('#next', [says('The form is fixed.')])
    await set.session.ask(FIRST)
    assert.equal(wordQuestions(set).length, 1)
    const took = await nextTurnTakes(set)
    assert.ok(took < SOON_MS, `it took ${took} ms`)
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
    const empty = '{"adds":"","moves":[],"now":"","steps":[],"learned":"","group":"","isNewGroup":false}'
    const gates = { first: null }
    let wordCalls = 0
    const set = await stage(t, {
      side: request => {
        if (!isForWords(request)) return { text: '{}' }
        wordCalls += 1
        return wordCalls === 1 ? gates.first.reply : { text: empty }
      },
    })
    gates.first = set.held({ text: empty })
    const beforeFinish = set.held(calls(todos(['Find the bug', 'completed'], ['Fix the bug', 'in_progress'])))
    const stop = set.held()
    set.model.script('#go', [
      calls(todos(['Find the bug', 'in_progress'], ['Fix the bug', 'pending'])),
      calls(bash('sleep 4', 'Open the page')),
      beforeFinish.reply,
      stop.reply,
    ])
    set.session.say(FIRST)
    await until('the first wording question', () => wordQuestions(set).length === 1)
    const firstAskedAt = Date.now()
    beforeFinish.open()
    await set.session.drawn(row => row.includes('✓ Find the bug'), { isWorking: true }, 'finished step drawn')
    assert.equal(wordQuestions(set).length, 1)
    gates.first.open()
    await until('the question about the finished step', () => wordQuestions(set).some(request => JSON.stringify(request).includes('Just finished: Find the bug')), 20_000)
    const elapsed = Date.now() - firstAskedAt
    assert.ok(elapsed < 18_000, `finished step wording took ${elapsed} ms after the first question`)
    stop.open()
    await set.session.turnEnds(1)
  })

  test('a chat closed in the middle of a turn keeps its count of questions when resumed', async t => {
    const defer = cleanups(t)
    const model = await startModel(defer)
    const box = sandbox(defer)
    const plugins = [askingOnlyOnce(box)]
    const slow = calls(bash('sleep 4', 'Build the page'))
    model.script('#go', [slow, slow, slow, slow])
    model.script('#next', [slow, says('The form is fixed.')])
    const first = await startSession({ defer, model, box, plugins })
    first.say(FIRST)
    await until('the one question', () => wordQuestions({ model }).length === 1)
    const id = first.messages.find(message => message.subtype === 'init').session_id
    await first.killed()
    const second = await startSession({ defer, model, box, plugins, resume: id })
    await second.ask(NEXT)
    assert.equal(wordQuestions({ model }).length, 1)
  })

  test('a cleared chat starts its own count of questions, and /resume goes back to the old one', { skip: !hasTmux() }, async t => {
    const defer = cleanups(t)
    const model = await startModel(defer)
    const box = sandbox(defer)
    model.script('#go', [calls(bash('sleep 4', 'Build the page')), says('The page is rebuilt.')])
    model.script('#next', [calls(bash('sleep 4', 'Fix the form')), says('The form is fixed.')])
    const terminal = await startTerminal({ defer, model, box, plugins: [askingOnlyOnce(box)] })
    await terminal.type(FIRST)
    await terminal.shows(/The page is rebuilt/)
    assert.equal(wordQuestions({ model }).length, 1)
    const [earlier] = fs.readdirSync(path.join(box.home, '.claude', 'projects'), { recursive: true }).filter(file => file.endsWith('.jsonl'))
    await terminal.type('/clear')
    await terminal.gone(/The page is rebuilt/)
    model.script('#new', [calls(bash('sleep 4', 'Write the notes')), says('The notes are written.')])
    await terminal.type('Write the release notes. #new')
    await terminal.shows(/The notes are written/)
    assert.equal(wordQuestions({ model }).length, 2)
    await terminal.type(`/resume ${path.basename(earlier, '.jsonl')}`)
    await terminal.shows(/The page is rebuilt/)
    await terminal.type(NEXT)
    await terminal.shows(/The form is fixed/)
    assert.equal(wordQuestions({ model }).length, 2)
  })
})
