import assert from 'node:assert/strict'
import { describe, test } from 'node:test'

import { buttonsIn, labelsIn, sleep, textIn, until } from './session.mjs'
import { agent, bash, calls, fold, read, says, stage, stepsShown, todos } from './stage.mjs'

const REQUEST = 'rebuild checkout for phone shoppers #go'
const WORKING = { isWorking: true }

const beadsOf = async (session, options = {}) => {
  await fold(session, options)
  return labelsIn(await session.pressKey('move:', 0, options), 'bead:')
}

describe('live desktop: things going wrong', { concurrency: 4 }, () => {
  test('calls that finish out of order keep their own outcome', async t => {
    const set = await stage(t)
    set.model.script('#go', [calls(bash('sleep 2', 'Slow and fine'), bash('false', 'Quick and failing'), bash('true', 'Quick and fine')), says('Done.')])
    await set.session.ask(REQUEST)
    const beads = await beadsOf(set.session)
    assert.equal(beads.length, 3, String(beads))
    assert.equal(beads.filter(label => label.startsWith('✕')).length, 1, String(beads))
    assert.match(beads.find(label => label.startsWith('✕')), /Quick and failing/)
  })

  test('an interrupted turn reads Stopped and leaves no bead running', async t => {
    const set = await stage(t)
    set.model.script('#go', [calls(todos(['Rebuild the page', 'in_progress'])), calls(bash('sleep 30', 'Wait a long time'))])
    set.session.say(REQUEST)
    await until('the command to start', async () => (await beadsOf(set.session, WORKING).catch(() => [])).some(label => label.includes('running')))
    await set.session.interrupt()
    await set.session.turnEnds(1)
    await set.session.drawn(words => words.startsWith('Stopped'))
    assert.ok((await beadsOf(set.session)).every(label => !label.includes('running')))
    await set.photograph('chaos-interrupted')
  })

  test('a broken plan, an unknown task and a missing file leave the map drawing', async t => {
    const set = await stage(t, { planTool: true, allow: 'Read,TodoWrite,mcp__ccd_turn__update_plan' })
    const plan = input => ({ name: 'mcp__ccd_turn__update_plan', input })
    set.model.script('#go', [
      calls(todos(['Rebuild the page', 'in_progress'])),
      calls(plan({ items: 'everything' })),
      calls(plan({ advance: 'yes', done: [-1, 99, 'two'], start: 1e9 })),
      calls(plan({ items: [null, {}, { content: 7 }] })),
      calls({ name: 'TaskUpdate', input: { taskId: '404', status: 'completed' } }),
      calls({ name: 'TodoWrite', input: { todos: 'all' } }),
      calls(read('no-such-file.ts')),
      says('Done.'),
    ])
    await set.session.ask(REQUEST)
    const rows = await stepsShown(set.session)
    assert.ok(rows.length >= 1 && rows.filter(row => row.startsWith('▶')).length <= 1, String(rows))
    assert.doesNotMatch(textIn(await set.session.render()), /undefined|\[object|NaN/)
  })

  test('control codes in a label do not take the map away or uncover a secret', async t => {
    const set = await stage(t)
    const code = '\u001b[31m'
    set.model.script('#go', [calls(bash('true', `Send API_TOKEN=Zq7Xw9${code}Kp4Lm2\u0000 now`)), says('Done.')])
    await set.session.ask(REQUEST)
    const beads = await beadsOf(set.session)
    assert.equal(beads.length, 1, String(beads))
    assert.doesNotMatch(beads[0], /Zq7Xw9|Kp4Lm2/)
    assert.match(beads[0], /\[hidden\]/)
  })

  test('the same call id sent twice is one bead that still presses', async t => {
    const set = await stage(t, { files: { 'a.ts': 'x' } })
    const twice = { ...read('a.ts'), id: 'toolu_same' }
    set.model.script('#go', [calls(twice), calls(twice), says('Done.')])
    await set.session.ask(REQUEST)
    assert.deepEqual(await beadsOf(set.session), ['⌕ Read a.ts'])
    await set.session.pressKey('bead:', 0)
  })

  test('two helpers at once each keep their own calls, whichever reports first', async t => {
    const set = await stage(t)
    const first = set.held()
    set.model.script('#go', [calls(agent('Trace the triggers', 'SUB1 trace', { run_in_background: true }), agent('Review the design', 'SUB2 review', { run_in_background: true })), says('Both away.'), says('One back.'), says('All back.')])
    set.model.script('SUB1', [{ ...first.reply, say: 'Traced.' }])
    set.model.script('SUB2', [calls(bash('true', 'Second look')), says('Reviewed.')])
    set.session.say(REQUEST)
    await set.session.drawn(words => words.startsWith('Waiting on Trace the triggers '))
    first.open()
    await set.session.drawn(words => !words.includes('Waiting on'))
    assert.equal((await beadsOf(set.session)).filter(label => label.startsWith('⑂')).length, 2)
  })

  test('hammering presses while calls arrive never leaves a broken drawing', async t => {
    const set = await stage(t, { files: { 'a.ts': 'x' } })
    const stop = set.held()
    set.model.script('#go', [calls(todos(['Rebuild the page', 'in_progress'])), ...Array.from({ length: 15 }, () => calls(read('a.ts'))), stop.reply])
    set.session.say(REQUEST)
    await set.session.drawn(words => words.includes('Rebuild'), WORKING)
    for (let round = 0; round < 25; round += 1) {
      const buttons = buttonsIn(await set.session.render(WORKING))
      if (buttons.length) await set.session.press(buttons[(round * 7) % buttons.length]).catch(() => {})
      else await sleep(100)
      assert.notEqual(textIn(await set.session.render(WORKING)), '')
    }
    stop.open()
    await set.session.turnEnds(1)
  })
})
