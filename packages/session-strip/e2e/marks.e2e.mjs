import assert from 'node:assert/strict'
import { describe, test } from 'node:test'

import { FINISHED, LEFT } from '../hooks/strip.ts'
import { buttonsIn, labelsIn, movesIn, textIn, topIn } from './session.mjs'
import { bash, calls, read, says, stage, todos } from './stage.mjs'

const REQUEST = 'rebuild checkout for phone shoppers #go'
const FILES = { 'src/a.ts': 'old' }
const judged = request => (JSON.stringify(request).includes('Steps to label') ? { text: '{}' } : { text: FINISHED })
const plan = (measure, rebuild) => calls(todos(['Measure the page', measure], ['Rebuild the page', rebuild]))

async function walked(t, moves, side = judged) {
  const set = await stage(t, { files: FILES, side })
  set.model.script('#go', moves)
  await set.session.ask(REQUEST)
  return set
}

const shows = (session, move) => session.drawn((_, tree) => movesIn(tree).includes(move), {}, `the move ${move}`)

const inkOf = (tree, prefix) => buttonsIn(tree, prefix).map(button => button.children.find(child => child.type === 'Text')?.props.color)

describe('live desktop: every row carries its own state', { concurrency: 4 }, () => {
  test('a failed step marks its sub-item, row and move, and a finished one reads done', async t => {
    const set = await walked(t, [plan('in_progress', 'pending'), calls(read('src/a.ts')), plan('completed', 'in_progress'), calls(bash('ls /no/such/place', 'Run the tests')), says('Done.')], () => ({ text: LEFT }))
    const closed = await shows(set.session, '✕ Rebuild page · failed')
    assert.equal(movesIn(closed), '✓ Measure page ✕ Rebuild page · failed')
    assert.match(topIn(closed), /○ Rebuild the page$/)
    const open = await set.session.pressKey('move:', 1)
    assert.deepEqual(labelsIn(open, 'step:'), ['✕ Rebuild page · failed'])
    assert.deepEqual(inkOf(open, 'step:'), ['error'])
    await set.photograph('marks-failed')
    const step = await set.session.pressKey('step:', 0)
    assert.deepEqual(labelsIn(step, 'part:'), ['✕ Run the tests failed'])
    await set.session.pressKey('move:', 1)
    const done = await set.session.pressKey('move:', 0)
    assert.deepEqual(inkOf(done, 'step:'), ['success'])
    assert.deepEqual(labelsIn(done, 'step:'), ['✓ Measure page'])
    const parts = await set.session.pressKey('step:', 0)
    assert.deepEqual(labelsIn(parts, 'part:'), ['⌕ Read a.ts ✓'])
  })

  test('a background command still running marks its sub-item, row and move as waiting', async t => {
    const set = await walked(t, [plan('in_progress', 'pending'), calls(bash('sleep 60', 'Run the slow build', { run_in_background: true })), says('Started.')])
    const closed = await shows(set.session, '◔ Measure page · waiting')
    assert.match(topIn(closed), /◔ Measure the page$/)
    const open = await set.session.pressKey('move:', 0)
    assert.deepEqual(labelsIn(open, 'step:'), ['◔ Measure page · waiting'])
    const step = await set.session.pressKey('step:', 0)
    assert.deepEqual(labelsIn(step, 'part:'), ['⌕ Run the slow build ◔ waiting'])
    assert.match(textIn(step), /Run slow build ◔ waiting/)
    assert.deepEqual(inkOf(step, 'step:'), ['warning'])
    await set.photograph('marks-waiting')
  })

  test('a question left open marks the current row and move as needing you, and planned rows stay planned', async t => {
    const set = await walked(t, [plan('in_progress', 'pending'), says('Which colour should the button be?')])
    const closed = await shows(set.session, '? Measure page · needs you')
    assert.equal(movesIn(closed), '? Measure page · needs you ○ Rebuild page')
    assert.match(topIn(closed), /\? Measure the page$/)
    const open = await set.session.pressKey('move:', 0)
    assert.deepEqual(labelsIn(open, 'step:'), ['? Measure page · needs you'])
    assert.equal(buttonsIn(open, 'move:').length, 2)
    assert.deepEqual(inkOf(open, 'step:'), ['warning'])
    await set.photograph('marks-needs-you')
  })
})
