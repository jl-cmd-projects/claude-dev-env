import fs from 'node:fs'
import path from 'node:path'
import { describe, test } from 'node:test'

import { FINISHED } from '../hooks/strip.ts'
import { startModel } from './model.mjs'
import { cleanups, sandbox, sleep, until } from './session.mjs'
import { bash, calls, says } from './stage.mjs'
import { hasTmux, startTerminal } from './terminal.mjs'

const REQUEST = 'rebuild checkout #go'
const slowBuild = calls(bash('sleep 300', 'Run the slow build', { run_in_background: true }))

async function atTheKeyboard(t, replies, options = {}) {
  const defer = cleanups(t)
  const model = await startModel(defer)
  model.onSide(() => ({ text: FINISHED }))
  model.script('#go', replies)
  const box = sandbox(defer)
  for (const [name, content] of Object.entries(options.home ?? {})) fs.writeFileSync(path.join(box.home, '.claude', name), content)
  const terminal = await startTerminal({ defer, model, box, ...options })
  await terminal.type(options.say ?? REQUEST)
  return { model, terminal }
}

describe('live terminal: a person at the keyboard', { concurrency: 4, skip: !hasTmux() }, () => {
  test('stopping the background work in /tasks ends the waiting line', async t => {
    const { terminal } = await atTheKeyboard(t, [slowBuild, says('The build is on its way.')])
    await terminal.shows(/⏳ Waiting on: Run the slow build/)
    await terminal.type('/tasks')
    await terminal.shows(/x to stop/)
    terminal.press('x')
    await terminal.shows(/✅ Fully done/)
  })

  test('stopping the background work ends the waiting line when the agent ended without a word', async t => {
    const { terminal } = await atTheKeyboard(t, [slowBuild, says(''), says(''), says(''), says('')])
    await terminal.shows(/⏳ Waiting on: Run the slow build/)
    await terminal.type('/tasks')
    await terminal.shows(/x to stop/)
    terminal.press('x')
    await terminal.shows(/❔ I stopped/)
  })

  test('stopping one of two background jobs leaves the other on the waiting line', async t => {
    const longCheck = calls(bash('sleep 301', 'Run the long check', { run_in_background: true }))
    const { terminal } = await atTheKeyboard(t, [slowBuild, longCheck, says('Both are on their way.')])
    await terminal.shows(/⏳ Waiting on: Run the slow build · Run the long check/)
    await terminal.type('/tasks')
    await terminal.shows(/x to stop/)
    terminal.press('x')
    await terminal.shows(/1 shell still running/)
    terminal.press('Escape')
    await terminal.shows(/⏳ Waiting on: Run the (slow build|long check)(\s+\[-\])?$/m)
  })

  test('background work that outlives /clear stays on the waiting line', async t => {
    const { terminal } = await atTheKeyboard(t, [slowBuild, says('The build is on its way.')])
    await terminal.shows(/⏳ Waiting on: Run the slow build/)
    await terminal.type('/clear')
    await terminal.gone(/The build is on its way/)
    await terminal.shows(/⏳ Waiting on: Run the slow build/)
  })

  test('a scheduled check the person cancelled does not come back after /clear', async t => {
    const load = calls({ name: 'ToolSearch', input: { query: 'select:ScheduleWakeup', max_results: 1 } })
    const wake = calls({ name: 'ScheduleWakeup', input: { delaySeconds: 600, reason: 'watch the deploy', prompt: '/loop check the deploy #go', noop: true } })
    const { terminal } = await atTheKeyboard(t, [load, wake, says('I will look again soon.')], { say: '/loop check the deploy #go', allow: 'ToolSearch,ScheduleWakeup' })
    await terminal.shows(/⏳ Waiting on: a scheduled check/)
    terminal.press('Escape')
    await terminal.shows(/wakeup cancelled/i)
    await terminal.type('/clear')
    await terminal.shows(/💬 Ready for your message/)
    await sleep(1500)
    await terminal.shows(/💬 Ready for your message/, 100)
  })

  test('a job that ended while a Stop hook kept the agent going does not come back after /clear', async t => {
    const refuse = 'cat | grep -q \'"stop_hook_active":true\' || { echo "check the docs" >&2; exit 2; }'
    const home = { 'settings.json': JSON.stringify({ hooks: { Stop: [{ hooks: [{ type: 'command', command: refuse }] }] } }) }
    const shortBuild = calls(bash('sleep 3', 'Run the short build', { run_in_background: true }))
    const { model, terminal } = await atTheKeyboard(t, [shortBuild, says('The build is on its way.'), calls(bash('sleep 7', 'Check the docs')), { status: 400 }], { home })
    await until('the hook to keep the agent going', () => model.asked.some(request => JSON.stringify(request.messages).includes('check the docs')))
    await terminal.shows(/I stopped before finishing/)
    await terminal.type('/clear')
    await terminal.shows(/💬 Ready for your message/)
    await sleep(1500)
    await terminal.shows(/💬 Ready for your message/, 100)
  })

  test('a job that ended in a turn the person stopped does not come back after /clear', async t => {
    const shortBuild = calls(bash('sleep 6', 'Run the short build', { run_in_background: true }))
    const { terminal } = await atTheKeyboard(t, [shortBuild, says('The build is on its way.'), { hold: new Promise(() => {}) }])
    await terminal.shows(/⏳ Waiting on: Run the short build/)
    await terminal.shows(/The build is on its way[^]*I am working/)
    terminal.press('Escape')
    await terminal.shows(/I stopped before finishing/)
    await terminal.type('/clear')
    await terminal.shows(/💬 Ready for your message/)
    await sleep(1500)
    await terminal.shows(/💬 Ready for your message/, 100)
  })
})
