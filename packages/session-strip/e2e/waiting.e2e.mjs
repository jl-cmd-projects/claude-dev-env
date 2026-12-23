import assert from 'node:assert/strict'
import { describe, test } from 'node:test'

import { SESSION_STRIP, textIn, until } from '../../agent-map/e2e/session.mjs'
import { agent, bash, calls, says, stage } from '../../agent-map/e2e/stage.mjs'

const background = (command, description) => calls(bash(command, description, { run_in_background: true }))
const WAITING = /⏳ Waiting on: (.*)$/

async function waitingAfter(t, turns, extra = {}) {
  const set = await stage(t, { plugins: [SESSION_STRIP], allow: 'Bash,Agent,CronCreate,ToolSearch', ...extra })
  set.model.script('#go', [...turns, says('Started.'), says('Noted.')])
  await set.session.ask('rebuild checkout #go')
  const shown = textIn(await set.session.drawn(words => words.includes('⏳')))
  await set.photograph(`strip-${t.name.replace(/\W+/g, '-').slice(0, 40)}`)
  return { set, named: shown.match(WAITING)?.[1] ?? shown }
}

describe('live desktop: the waiting line says what is waited on', { concurrency: 4 }, () => {
  test('a description names the work', async t => {
    const { named } = await waitingAfter(t, [background('sleep 60', 'Run the slow build')])
    assert.equal(named, 'Run the slow build')
  })

  test('a long description is cut short', async t => {
    const { named } = await waitingAfter(t, [background('sleep 60', 'Build every page of the whole shop for phones and desktops')])
    assert.ok([...named].length <= 36, named)
    assert.match(named, /^Build every page.*…$/)
  })

  test('a task with no description of its own is a command', async t => {
    const { named } = await waitingAfter(t, [background('sleep 60', 'sleep 60')])
    assert.equal(named, 'a command')
  })

  test('a description that looks secret is not shown', async t => {
    const { named } = await waitingAfter(t, [background('sleep 60', 'Sign in with password=fake-hunter2')])
    assert.equal(named, 'a command')
  })

  test('past two names the rest are counted', async t => {
    const { named } = await waitingAfter(t, [background('sleep 61', 'Build one'), background('sleep 62', 'Build two'), background('sleep 63', 'Build three')])
    assert.equal(named, 'Build one · Build two +1 more')
  })

  test('a helper is named by its task', async t => {
    const set = await stage(t, { plugins: [SESSION_STRIP], allow: 'Agent' })
    const away = set.held()
    set.model.script('#go', [calls(agent('Trace the triggers', 'SUB1 trace', { run_in_background: true })), says('The helper is away.'), says('All done.')])
    set.model.script('SUB1', [{ ...away.reply, say: 'Traced.' }])
    await set.session.ask('rebuild checkout #go')
    await set.session.drawn(words => words.includes('⏳ Waiting on: Trace the triggers'))
    away.open()
    await set.session.turnEnds(2)
    await set.session.drawn(words => !words.includes('⏳'))
  })

  test('a scheduled check is named', async t => {
    const { named } = await waitingAfter(t, [calls({ name: 'ToolSearch', input: { query: 'select:CronCreate', max_results: 1 } }), calls({ name: 'CronCreate', input: { cron: '0 9 1 1 *', prompt: 'look again' } })])
    assert.equal(named, 'a scheduled check')
  })

  test('the next turn clears the line', async t => {
    const { set } = await waitingAfter(t, [background('sleep 60', 'Run the slow build')])
    const stop = set.held()
    set.model.script('#again', [stop.reply])
    set.session.say('check the sign in page #again')
    await until('the next turn', async () => !textIn(await set.session.render({ isWorking: true })).includes('⏳'))
  })
})
