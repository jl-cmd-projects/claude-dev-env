import assert from 'node:assert/strict'
import { describe, test } from 'node:test'

import { textIn } from './session.mjs'
import { agent, bash, calls, says, stage } from './stage.mjs'

const background = (command, description) => calls(bash(command, description, { run_in_background: true }))

async function waitingAfter(t, turns) {
  const set = await stage(t, { allow: 'Bash,Agent,CronCreate,ToolSearch' })
  set.model.script('#go', [...turns, says('Started.'), says('Noted.')])
  await set.session.ask('rebuild checkout #go')
  return { set, row: textIn(await set.session.drawn(words => words.includes('⏳'), {}, 'a row with the waiting mark ⏳')) }
}

describe('live desktop: the waiting line says what is waited on', { concurrency: 8 }, () => {
  test('a description names the work', async t => {
    const { row } = await waitingAfter(t, [background('sleep 60', 'Run the slow build')])
    assert.equal(row, '⏳ Waiting on: Run the slow build')
  })

  test('a long description is cut short', async t => {
    const { row } = await waitingAfter(t, [background('sleep 60', 'Build every page of the whole shop for phones and desktops')])
    assert.equal(row, '⏳ Waiting on: Build every page of the whole shop…')
  })

  test('a task with no description of its own is a command', async t => {
    const { row } = await waitingAfter(t, [background('sleep 60', 'sleep 60')])
    assert.equal(row, '⏳ Waiting on: a command')
  })

  test('a description that looks secret is not shown', async t => {
    const { row } = await waitingAfter(t, [background('sleep 60', 'Sign in with password=fake-hunter2')])
    assert.equal(row, '⏳ Waiting on: a command')
  })

  test('past two names the rest are counted', async t => {
    const { row } = await waitingAfter(t, [background('sleep 61', 'Build one'), background('sleep 62', 'Build two'), background('sleep 63', 'Build three')])
    assert.equal(row, '⏳ Waiting on: Build one · Build two +1 more')
  })

  test('a helper is named by its task', async t => {
    const set = await stage(t, { allow: 'Agent' })
    const away = set.held()
    set.model.script('#go', [calls(agent('Trace the triggers', 'SUB1 trace', { run_in_background: true })), says('The helper is away.'), says('All done.')])
    set.model.script('SUB1', [{ ...away.reply, say: 'Traced.' }])
    await set.session.ask('rebuild checkout #go')
    await set.session.reads('⏳ Waiting on: Trace the triggers')
    away.open()
    await set.session.turnEnds(2)
    await set.session.reads('❔ I stopped. I could not tell whether I am done')
  })

  test("a helper's own turns leave the line alone", async t => {
    const set = await stage(t, { allow: 'Agent' })
    const first = set.held(calls(agent('Pick a color', 'SUB2 pick', { run_in_background: false })))
    set.model.script('#go', [calls(agent('Trace the triggers', 'SUB1 trace', { run_in_background: true })), says('The helper is away.')])
    set.model.script('SUB1', [first.reply, set.held().reply])
    set.model.script('SUB2', [says('Which color should it be?')])
    await set.session.ask('rebuild checkout #go')
    await set.session.reads('⏳ Waiting on: Trace the triggers')
    first.open()
    await set.reaches(1, 'Which color should it be?')
    assert.equal(await set.session.row(), '⏳ Waiting on: Trace the triggers')
  })

  test('a scheduled check is named', async t => {
    const { row } = await waitingAfter(t, [calls({ name: 'ToolSearch', input: { query: 'select:CronCreate', max_results: 1 } }), calls({ name: 'CronCreate', input: { cron: '0 9 1 1 *', prompt: 'look again' } })])
    assert.equal(row, '⏳ Waiting on: a scheduled check')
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
