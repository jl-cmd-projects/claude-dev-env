import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { describe, test } from 'node:test'

import { gate, startModel } from './model.mjs'
import { photographTerminal } from './render.mjs'
import { AGENT_MAP, SESSION_STRIP, sandbox, sleep } from './session.mjs'
import { agent, bash, calls, read, says, todos } from './stage.mjs'
import { hasTmux, startTerminal } from './terminal.mjs'

const REQUEST = 'rebuild checkout for phone shoppers #go'
const BOTH = [SESSION_STRIP, AGENT_MAP]
const STRIP_LINE = /(?:[⏳❔✅✋⏹]|⏸(?! manual)) /u

async function open(t, options = {}) {
  const model = await startModel()
  const box = sandbox()
  fs.writeFileSync(path.join(box.work, 'a.ts'), 'x')
  const terminal = await startTerminal({ model, box, plugins: BOTH, allow: 'Agent,Read,Bash,TodoWrite', ...options })
  const gates = []
  t.after(async () => {
    gates.forEach(each => each.open())
    model.close()
    await terminal.close()
  })
  const held = () => {
    const made = gate()
    gates.push(made)
    return made
  }
  const photograph = name => photographTerminal(name, terminal.colored(), terminal.size.columns)
  return { model, terminal, held, photograph }
}

describe('live terminal: both strips loaded', { skip: !hasTmux(), concurrency: 3 }, () => {
  test('while helpers run the map stands alone and names them, and the strip comes back after', async t => {
    const { model, terminal, held, photograph } = await open(t)
    const one = held()
    const two = held()
    model.script('#go', [calls(agent('Trace the triggers', 'SUB1 trace', { run_in_background: true })), calls(agent('Review the design', 'SUB2 review', { run_in_background: true })), says('Both helpers are away.'), says('One back.'), says('All done.')])
    model.script('SUB1', [{ hold: one.wait, say: 'Traced.' }])
    model.script('SUB2', [{ hold: two.wait, say: 'Reviewed.' }])
    await terminal.type(REQUEST)
    await terminal.shows(/Waiting on Trace the triggers, Review the design/)
    assert.doesNotMatch(terminal.screen(), STRIP_LINE)
    await photograph('terminal-both-waiting')
    one.open()
    await terminal.shows(/Waiting on Review the design/)
    assert.doesNotMatch(terminal.screen(), STRIP_LINE)
    two.open()
    await terminal.gone(/Waiting on/)
    await terminal.shows(STRIP_LINE)
    assert.match(terminal.screen(), /rebuild checkout/)
    await photograph('terminal-both-after')
  })

  test('clicking opens a move, a step, a part and the cross folds it all', async t => {
    const { model, terminal, held, photograph } = await open(t)
    const stop = held()
    model.script('#go', [calls(todos(['Measure the page', 'in_progress'])), calls(read('a.ts')), { hold: stop.wait }])
    await terminal.type(REQUEST)
    await terminal.shows(/▶ Measure page/)
    await sleep(1500)
    await terminal.click('Measure page', { last: true })
    await terminal.shows(/✕/)
    await terminal.click('▶ Measure page', { last: true })
    await terminal.shows(/Read a\.ts/)
    await photograph('terminal-open-step')
    await terminal.click('Read a.ts', { last: true })
    await terminal.shows(/Read a\.ts/)
    await photograph('terminal-open-part')
    await terminal.click('✕')
    await terminal.gone(/✕/)
    assert.doesNotMatch(terminal.screen(), /Read a\.ts(?![^]*❯)/)
  })

  test('a narrow window keeps the map drawn', async t => {
    const { model, terminal, held, photograph } = await open(t)
    const stop = held()
    model.script('#go', [calls(todos(['Measure the page', 'completed'], ['Rebuild the page', 'in_progress'], ['Publish the page', 'pending'])), { hold: stop.wait }])
    await terminal.type(REQUEST)
    await terminal.shows(/Rebuild page/)
    for (const width of [60, 40, 24]) {
      terminal.resize(width)
      await sleep(1200)
      assert.match(terminal.screen(), /Rebuild/, `${width} columns`)
    }
    await photograph('terminal-narrow-24')
  })

  test('a background command leaves the strip to name what is waited on', async t => {
    const { model, terminal, photograph } = await open(t)
    model.script('#go', [calls(bash('sleep 60', 'Run the slow build', { run_in_background: true })), says('Started.')])
    await terminal.type(REQUEST)
    await terminal.shows(/Waiting on: Run the slow build/)
    await photograph('terminal-strip-waiting')
  })
})
