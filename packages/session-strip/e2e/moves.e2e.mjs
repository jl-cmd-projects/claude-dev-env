import assert from 'node:assert/strict'
import { describe, test } from 'node:test'

import { startModel } from './model.mjs'
import { FINISHED } from '../hooks/strip.ts'
import { cleanups, movesIn, nodesOf, sandbox, textIn } from './session.mjs'
import { ask, bash, calls, says, stage, todos } from './stage.mjs'
import { hasTmux, startTerminal } from './terminal.mjs'

const WORKING = { isWorking: true }
const REQUEST = 'Fix the signup form on phones. #go'
const GOAL = '⚑ Fix the signup form on phones'
const ACTS = '▶ Understand the request ○ Make the change ○ Check it works'
const PLAN = [['Find the bug', 'in_progress'], ['Rebuild the form', 'pending'], ['Test on phones', 'pending'], ['Tell the team', 'pending']]
const STEPS = '▶ Find the bug ○ Rebuild the form ○ Test on phones ○ Tell the team'

async function working(t, replies, { say = REQUEST, marker = '#go', ...options } = {}) {
  const set = await stage(t, options)
  set.model.script(marker, [...replies, set.held().reply])
  set.session.say(say)
  await set.reaches(replies.length, marker)
  return set
}

const barsIn = tree => nodesOf(tree).flatMap(node => (node.type === 'Box' && node.props?.backgroundColor) || [])

describe('live moves', { concurrency: 8 }, () => {
  for (const surface of ['desktop', 'vscode', 'mobile'])
    test(`the line under working says what the current step is on ${surface}`, async t => {
      const set = await working(t, [calls(todos(...PLAN))], { surface })
      await set.session.reads(`⚙️ I am working Finding bug ${STEPS}`, WORKING)
      assert.equal(await set.session.row({ ...WORKING, columns: 30 }), `⚙️ I am working Finding bug ${STEPS}`)
    })

  for (const surface of ['desktop', 'vscode', 'mobile'])
    test(`three moves show the current one and the goal, with one bar piece for each step on ${surface}`, async t => {
      const set = await working(t, [calls(todos(...PLAN))], { surface })
      const row = `▶ Find bug ○ Rebuild form ○ Tell team ${GOAL}`
      assert.deepEqual(barsIn(await set.session.moves(row, WORKING)), ['suggestion', 'promptBorder', 'promptBorder', 'promptBorder'])
      for (const columns of [140, 71, 46, 30]) assert.equal(movesIn(await set.session.render({ ...WORKING, columns })), row)
    })

  test('the moves leave the row before a step does when rows run out', async t => {
    const set = await working(t, [calls(todos(...PLAN))])
    await set.session.moves(`▶ Find bug ○ Rebuild form ○ Tell team ${GOAL}`, WORKING)
    const short = await set.session.render({ ...WORKING, rows: 5 })
    assert.equal(textIn(short), '⚙️ I am working Finding bug ▶ Find the bug ○ Rebuild the form +2 more')
  })

  test('a finished verdict marks every move done, with or without a plan', async t => {
    for (const [replies, moves] of [[[], '✓ Understand the request ✓ Make the change ✓ Check it works'], [[calls(todos(['Build it', 'completed'], ['Ship it', 'in_progress']))], '✓ Build it ✓ Ship it']]) {
      const set = await stage(t, { side: () => ({ text: FINISHED }) })
      set.model.script('#go', [...replies, says('Merged.')])
      await set.session.ask(REQUEST)
      await set.session.moves(`${moves} ${GOAL}`)
    }
  })

  test('with no plan and no answer from the small model the line comes from the request', async t => {
    const set = await working(t, [], { side: () => ({ status: 500 }) })
    await set.session.reads('⚙️ I am working Fixing signup form on phones', WORKING)
    await set.session.moves(`${ACTS} ${GOAL}`, WORKING)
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
    await set.session.moves(`${ACTS} ⚑ fix the signup form`, WORKING)
  })

  test('a chat message is never the goal or the line', async t => {
    const set = await working(t, [], { say: 'thanks, the checks look good to me #hi', marker: '#hi' })
    await set.session.reads('⚙️ I am working Working on your request', WORKING)
    await set.session.moves(ACTS, WORKING)
  })

  test('clearing the chat takes the line, the moves and the goal away', async t => {
    const set = await working(t, [calls(todos(...PLAN))])
    await set.session.drawn(words => words.includes('Finding bug'), WORKING)
    await set.session.interrupt()
    set.session.say('/clear')
    await set.session.reads('⚙️ I am working', WORKING)
    await set.session.moves('', WORKING)
  })

  test('control characters, a command and a file name never reach the line or the moves', async t => {
    const set = await working(t, [calls(todos(['Build\u0007 the \u001b[31mform', 'in_progress']))])
    await set.session.drawn(words => words.startsWith('⚙️ I am working Building form ▶'), WORKING)
    await set.session.moves(`▶ Build form ${GOAL}`, WORKING)
    const other = await working(t, [calls(todos(['Edit src/form.ts', 'in_progress']))])
    await other.session.drawn(words => words.startsWith('⚙️ I am working Fixing signup form on phones ▶'), WORKING)
    await other.session.moves(`▶ The whole job ${GOAL}`, WORKING)
  })

  test('while a question waits the strip does not say it is working on something', async t => {
    const set = await stage(t)
    set.model.script('#go', [calls(ask('Which color do you want?'))])
    set.session.say(REQUEST)
    await set.session.reads('✋ I need you → Which color do you want?', WORKING)
    await set.session.moves(`${ACTS} ${GOAL}`, WORKING)
  })

  test('a password in a step and in a request never reaches the moves', async t => {
    const set = await working(t, [calls(todos(['Log in with password=Zq7canary', 'in_progress']))], { say: 'Log in with password=Zq7canary. #go' })
    const tree = await set.session.drawn((_, drawn) => movesIn(drawn).startsWith('▶'), WORKING)
    assert.ok(!JSON.stringify(tree).includes('Zq7'), textIn(tree))
  })

  test('nothing is drawn under a survey while the moves are there', async t => {
    const set = await working(t, [calls(todos(...PLAN))])
    await set.session.drawn(words => words.includes('Finding bug'), WORKING)
    assert.equal(await set.session.row({ ...WORKING, props: { hasSurvey: true } }), '')
  })

  test('in the terminal the line and the moves stay readable, wide and narrow', { skip: !hasTmux(), timeout: 120_000 }, async t => {
    const defer = cleanups(t)
    const model = await startModel(defer)
    const terminal = await startTerminal({ defer, model, box: sandbox(defer), columns: 100, rows: 40 })
    model.script('#go', [calls(todos(...PLAN)), calls(bash('sleep 100', 'Build the site'))])
    await terminal.type(REQUEST)
    terminal.resize(100)
    await terminal.shows(/I am working.*\n *Finding bug *\n.*\n *▶ Find bug +○ Rebuild form +○ Tell team +⚑ Fix the signup form on phones *\n *▶ Find the bug/)
    terminal.resize(30)
    await terminal.shows(/I am working.*\n *Finding bug *\n *▶ Find bug *\n *○ Rebuild form *\n *○ Tell team *\n *⚑ Fix the signup form.*\n *▶ Find the bug/)
  })
})
