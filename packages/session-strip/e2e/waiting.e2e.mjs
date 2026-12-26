import assert from 'node:assert/strict'
import { describe, test } from 'node:test'

import { gate, startModel } from './model.mjs'
import { cleanups, restIn, until } from './session.mjs'
import { agent, ask, bash, calls, says, stage } from './stage.mjs'
import { hasTmux, startTerminal } from './terminal.mjs'

const background = (command, description) => calls(bash(command, description, { run_in_background: true }))

async function waitingAfter(t, turns) {
  const set = await stage(t, { allow: 'Bash,Agent,CronCreate,ToolSearch' })
  set.model.script('#go', [...turns, says('Started.'), says('Noted.')])
  await set.session.ask('rebuild checkout #go')
  return { set, row: restIn(await set.session.drawn(words => words.includes('⏳'), {}, 'a row with the waiting mark ⏳')) }
}

describe('live desktop: the waiting line says what is waited on', { concurrency: 8 }, () => {
  test('a description names the work', async t => {
    const { row } = await waitingAfter(t, [background('sleep 60', 'Run the slow build')])
    assert.equal(row, '⏳ Waiting on: Run the slow build Check status')
  })

  test('a long description is cut short', async t => {
    const { row } = await waitingAfter(t, [background('sleep 60', 'Build every page of the whole shop for phones and desktops')])
    assert.equal(row, '⏳ Waiting on: Build every page of the whole shop… Check status')
  })

  test('a task with no description of its own is a command', async t => {
    const { row } = await waitingAfter(t, [background('sleep 60', 'sleep 60')])
    assert.equal(row, '⏳ Waiting on: a command Check status')
  })

  test('a description that looks secret is not shown', async t => {
    const { row } = await waitingAfter(t, [background('sleep 60', 'Sign in with password=fake-hunter2')])
    assert.equal(row, '⏳ Waiting on: a command Check status')
  })

  test('past two names the rest are counted', async t => {
    const { row } = await waitingAfter(t, [background('sleep 61', 'Build one'), background('sleep 62', 'Build two'), background('sleep 63', 'Build three')])
    assert.equal(row, '⏳ Waiting on: Build one · Build two +1 more Check status')
  })

  test('a helper is named by its task', async t => {
    const set = await stage(t, { allow: 'Agent' })
    const away = set.held()
    set.model.script('#go', [calls(agent('Trace the triggers', 'SUB1 trace', { run_in_background: true })), says('The helper is away.'), says('All done.')])
    set.model.script('SUB1', [{ ...away.reply, say: 'Traced.' }])
    await set.session.ask('rebuild checkout #go')
    await set.session.reads('⏳ Waiting on: Trace the triggers Check status')
    away.open()
    await set.session.turnEnds(2)
    await set.session.reads('❔ I stopped. I could not tell whether I am done Continue')
  })

  test('two helpers are both named until their reports arrive', async t => {
    const set = await stage(t, { allow: 'Agent,Bash' })
    const [first, second] = [set.held(calls(bash('true', 'First look'))), set.held(calls(bash('true', 'Second look')))]
    set.model.script('#go', [
      calls(agent('Trace the triggers', 'SUB1 trace', { run_in_background: true }), agent('Review the design', 'SUB2 review', { run_in_background: true })),
      says('Both are away.'),
      says('One is back.'),
      says('Both are back.'),
    ])
    set.model.script('SUB1', [first.reply, says('Traced.')])
    set.model.script('SUB2', [second.reply, says('Reviewed.')])
    await set.session.ask('rebuild checkout #go')
    await set.session.reads('⏳ Waiting on: Trace the triggers · Review the design Check status')
    second.open()
    await set.session.reads('⏳ Waiting on: Trace the triggers Check status')
    first.open()
    await set.session.reads('❔ I stopped. I could not tell whether I am done Continue')
  })

  test('in the terminal both helpers stay named through a narrow window and a question, and the one left is named after an interrupt', { skip: !hasTmux() }, async t => {
    const defer = cleanups(t)
    const model = await startModel(defer)
    const [first, second, busy] = [gate(), gate(), gate()]
    defer(() => [first, second, busy].forEach(each => each.open()))
    model.script('#go', [calls(agent('Trace the triggers', 'SUB1 trace', { run_in_background: true }), agent('Review the design', 'SUB2 review', { run_in_background: true })), says('Both are away.'), says('One is back.'), says('Both are back.')])
    model.script('SUB1', [{ hold: first.wait, ...says('Traced.') }])
    model.script('SUB2', [{ hold: second.wait, ...says('Reviewed.') }])
    model.script('#pick', [calls(ask('Which color do you want?')), says('Thanks.')])
    model.script('#busy', [{ hold: busy.wait, ...says('Too late.') }])
    const terminal = await startTerminal({ defer, model, allow: 'Agent' })
    const both = /^⏳ Waiting on: Trace the triggers · Review the design/m
    await terminal.type('rebuild checkout #go')
    await terminal.shows(both)
    terminal.resize(60)
    await terminal.shows(both)
    await terminal.type('pick one #pick')
    await terminal.shows(/❯ 1\. Red/)
    await until(
      'the answer to be taken',
      () => {
        if (/❯ 1\. Red/.test(terminal.screen())) terminal.press('Enter')
        return /Thanks\./.test(terminal.screen())
      },
      undefined,
      100,
    )
    await terminal.shows(both)
    await terminal.type('one more thing #busy')
    await terminal.shows(/I am working/)
    terminal.press('Escape')
    await terminal.shows(/I stopped before finishing/)
    second.open()
    await terminal.shows(/^⏳ Waiting on: Trace the triggers\s+\[-\]$/m)
    first.open()
    await terminal.shows(/I could not tell whether I am done/)
  })

  test("a helper's own turns leave the line alone", async t => {
    const set = await stage(t, { allow: 'Agent' })
    const first = set.held(calls(agent('Pick a color', 'SUB2 pick', { run_in_background: false })))
    set.model.script('#go', [calls(agent('Trace the triggers', 'SUB1 trace', { run_in_background: true })), says('The helper is away.')])
    set.model.script('SUB1', [first.reply, set.held().reply])
    set.model.script('SUB2', [says('Which color should it be?')])
    await set.session.ask('rebuild checkout #go')
    await set.session.reads('⏳ Waiting on: Trace the triggers Check status')
    first.open()
    await set.reaches(1, 'Which color should it be?')
    assert.equal(await set.session.row(), '⏳ Waiting on: Trace the triggers Check status')
  })

  test('a scheduled check is named', async t => {
    const { row } = await waitingAfter(t, [calls({ name: 'ToolSearch', input: { query: 'select:CronCreate', max_results: 1 } }), calls({ name: 'CronCreate', input: { cron: '0 9 1 1 *', prompt: 'look again' } })])
    assert.equal(row, '⏳ Waiting on: a scheduled check Check status')
  })

  test('a message from another session leaves an open question up', async t => {
    const set = await stage(t)
    set.model.script('#go', [says('Which color should I use?')])
    await set.session.ask('paint the button #go')
    await set.session.reads('✋ I need you → Which color should I use?')
    set.model.script('#again', [says('Everything is finished.')])
    set.session.say('<cross-session-message from-session="session_0lead">\nThe docs are merged.\n</cross-session-message> #again')
    await set.session.turnEnds(2)
    await set.session.reads('✋ I need you → Which color should I use?')
  })

  test('the next turn clears the line', async t => {
    const { set } = await waitingAfter(t, [background('sleep 60', 'Run the slow build')])
    const stop = set.held()
    set.model.script('#again', [stop.reply])
    set.session.say('check the sign in page #again')
    await set.reaches(0, '#again')
    await set.session.reads('⚙️ I am working Checking sign in page again', { isWorking: true })
    assert.equal(await set.session.row(), '💬 Ready for your message')
  })
})
