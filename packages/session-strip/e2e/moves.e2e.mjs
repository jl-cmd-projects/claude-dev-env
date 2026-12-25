import assert from 'node:assert/strict'
import { describe, test } from 'node:test'

import { startModel } from './model.mjs'
import { cleanups, sandbox } from './session.mjs'
import { ask, bash, calls, stage, todos } from './stage.mjs'
import { hasTmux, startTerminal } from './terminal.mjs'

const WORKING = { isWorking: true }
const REQUEST = 'Fix the signup form on phones. #go'
const PLAN = [['Find the bug', 'in_progress'], ['Rebuild the form', 'pending'], ['Test on phones', 'pending'], ['Tell the team', 'pending']]
const STEPS = '▶ Find the bug ○ Rebuild the form ○ Test on phones ○ Tell the team'

async function working(t, replies, { say = REQUEST, marker = '#go', ...options } = {}) {
  const set = await stage(t, options)
  set.model.script(marker, [...replies, set.held().reply])
  set.session.say(say)
  await set.reaches(replies.length, marker)
  return set
}

describe('live now line', { concurrency: 8 }, () => {
  for (const surface of ['desktop', 'vscode', 'mobile'])
    test(`the line under working says what the current step is on ${surface}`, async t => {
      const set = await working(t, [calls(todos(...PLAN))], { surface })
      await set.session.reads(`⚙️ I am working Finding bug ${STEPS}`, WORKING)
      assert.equal(await set.session.row({ ...WORKING, columns: 30 }), `⚙️ I am working Finding bug ${STEPS}`)
    })

  test('with no plan and no answer from the small model the line comes from the request', async t => {
    const set = await working(t, [], { side: () => ({ status: 500 }) })
    await set.session.reads('⚙️ I am working Fixing signup form on phones', WORKING)
  })

  test('with every step finished the line says it is finishing up', async t => {
    const set = await working(t, [calls(todos(['Find the bug', 'completed']))])
    await set.session.reads('⚙️ I am working Finishing up ✓ Find the bug', WORKING)
  })

  test('after a slash command nothing shows the old request', async t => {
    const set = await stage(t, { files: { '.claude/commands/fix.md': 'Fix this: $ARGUMENTS' } })
    set.model.script('#old', [calls(bash('ls', 'List the pages'))])
    set.model.script('#go', [set.held().reply])
    await set.session.ask('Rebuild the checkout page. #old')
    set.session.say('/fix the signup form. #go')
    await set.session.reads('⚙️ I am working Fixing signup form', WORKING)
  })

  test('a chat message is never the line', async t => {
    const set = await working(t, [], { say: 'thanks, the checks look good to me #hi', marker: '#hi' })
    await set.session.reads('⚙️ I am working Working on your request', WORKING)
  })

  test('clearing the chat takes the line away', async t => {
    const set = await working(t, [calls(todos(...PLAN))])
    await set.session.drawn(words => words.includes('Finding bug'), WORKING)
    await set.session.interrupt()
    set.session.say('/clear')
    await set.session.reads('⚙️ I am working', WORKING)
  })

  test('control characters, a command and a file name never reach the line', async t => {
    const set = await working(t, [calls(todos(['Build\u0007 the \u001b[31mform', 'in_progress']))])
    await set.session.drawn(words => words.startsWith('⚙️ I am working Building form ▶'), WORKING)
    const other = await working(t, [calls(todos(['Edit src/form.ts', 'in_progress']))])
    await other.session.drawn(words => words.startsWith('⚙️ I am working Fixing signup form on phones ▶'), WORKING)
  })

  test('while a question waits the strip does not say it is working on something', async t => {
    const set = await stage(t)
    set.model.script('#go', [calls(ask('Which color do you want?'))])
    set.session.say(REQUEST)
    await set.session.reads('✋ I need you → Which color do you want?', WORKING)
  })

  test('nothing is drawn under a survey while the line is there', async t => {
    const set = await working(t, [calls(todos(...PLAN))])
    await set.session.drawn(words => words.includes('Finding bug'), WORKING)
    assert.equal(await set.session.row({ ...WORKING, props: { hasSurvey: true } }), '')
  })

  test('in the terminal the line stays readable, wide and narrow', { skip: !hasTmux(), timeout: 120_000 }, async t => {
    const defer = cleanups(t)
    const model = await startModel(defer)
    const terminal = await startTerminal({ defer, model, box: sandbox(defer), columns: 100, rows: 40 })
    model.script('#go', [calls(todos(...PLAN)), calls(bash('sleep 100', 'Build the site'))])
    await terminal.type(REQUEST)
    for (const columns of [100, 30]) {
      terminal.resize(columns)
      await terminal.shows(/I am working.*\n *Finding bug *\n *▶ Find the bug/)
    }
  })
})
