import fs from 'node:fs'
import path from 'node:path'
import { describe, test } from 'node:test'

import { FINISHED } from '../hooks/strip.ts'
import { startModel } from './model.mjs'
import { cleanups, sandbox, sleep, until } from './session.mjs'
import { bash, calls, says, stage, todos } from './stage.mjs'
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

  const plan = calls(todos(['Read the login', 'completed'], ['Rebuild the login', 'in_progress'], ['Ship the login', 'pending']))
  const stoppedPlan = async t => {
    const set = await atTheKeyboard(t, [plan, { hold: new Promise(() => {}) }])
    await set.terminal.shows(/▶ Rebuild the login/)
    set.terminal.press('Escape')
    await set.terminal.shows(/I stopped before finishing/)
    return set
  }

  test('Escape in the middle of a plan leaves no step marked as running', async t => {
    const { terminal } = await stoppedPlan(t)
    await terminal.shows(/✓ Read the login[^]*○ Rebuild the login[^]*○ Ship the login/)
  })

  test('a question answered after a stopped plan reads ready without the old plan', async t => {
    const { model, terminal } = await stoppedPlan(t)
    model.script('#aside', [says('It is a quarter past nine.')])
    await terminal.type('what time is it #aside')
    await terminal.shows(/It is a quarter past nine[^]*💬 Ready for your message/)
    await terminal.gone(/[▶○] (Rebuild|Ship) the login/)
  })

  test('stopping the next request does not bring the old plan back', async t => {
    const { model, terminal } = await stoppedPlan(t)
    model.script('#other', [{ hold: new Promise(() => {}) }])
    await terminal.type('do something else entirely #other')
    await terminal.gone(/[▶○] (Rebuild|Ship) the login/)
    terminal.press('Escape')
    await terminal.shows(/I stopped before finishing/)
    await sleep(1000)
    await terminal.gone(/[▶○] (Rebuild|Ship) the login/)
  })

  test('a new list after a stopped one reads fully done when it is finished', async t => {
    const { model, terminal } = await atTheKeyboard(t, [plan, calls(bash('echo hi', 'Look around')), { hold: new Promise(() => {}) }])
    await terminal.shows(/echo hi[^]*▶ Rebuild the login/)
    terminal.press('Escape')
    await terminal.shows(/I stopped before finishing/)
    model.script('#footer', [calls(todos(['Fix the footer', 'in_progress'])), calls(todos(['Fix the footer', 'completed'])), says('The footer is fixed.')])
    await terminal.type('drop the login plan and fix the footer #footer')
    await terminal.shows(/✅ Fully done[^]*✓ Fix the footer/)
  })

  test('a plan stays on the row after a failed request', async t => {
    const { model, terminal } = await atTheKeyboard(t, [plan, { status: 400 }])
    await terminal.shows(/I stopped before finishing/)
    model.script('#on', [says('The login is rebuilt, and it still has to ship.')])
    await terminal.type('continue #on')
    await terminal.shows(/still has to ship[^]*Not done[^]*▶ Rebuild the login/)
  })

  test('Escape on a permission dialog reads stopped', async t => {
    const { terminal } = await atTheKeyboard(t, [calls(bash('touch made', 'Make a file'))], { allow: 'TodoWrite' })
    await terminal.shows(/Do you want to/)
    terminal.press('Escape')
    await terminal.shows(/I stopped before finishing/)
  })
})

describe('live desktop: a person who stops the agent', { concurrency: 4 }, () => {
  const create = subject => calls({ name: 'TaskCreate', input: { subject, description: subject } })
  const mark = (taskId, status) => calls({ name: 'TaskUpdate', input: { taskId, status } })
  const start = taskId => mark(taskId, 'in_progress')
  const stoppedTasks = async t => {
    const set = await stage(t, { tasks: 'task', side: () => ({ text: FINISHED }) })
    set.model.script('#go', [create('Build it'), create('Ship it'), start('1'), set.held().reply])
    set.session.say(REQUEST)
    await set.reaches(3)
    await set.session.interrupt()
    await set.session.reads('⏹️ I stopped before finishing ○ Build it ○ Ship it')
    return set
  }

  test('a stopped plan comes back when the agent picks it up again', async t => {
    const set = await stoppedTasks(t)
    set.model.script('#aside', [says('It is a quarter past nine.')])
    set.model.script('#again', [create('Fix the footer'), mark('3', 'completed'), start('1'), says('The footer is fixed.')])
    set.session.say('what time is it #aside')
    await set.session.reads('💬 Ready for your message')
    set.session.say('carry on with the plan #again')
    await set.session.reads('⏸️ Not done. Work is left ▶ Build it ○ Ship it ✓ Fix the footer')
  })

  const PLAN_TOOL = 'mcp__ccd_turn__update_plan'
  const plan = input => calls({ name: PLAN_TOOL, input })
  const stoppedPlan = async (t, ...moves) => {
    const items = [{ content: 'Build it', status: 'in_progress' }, { content: 'Test it', status: 'pending' }, { content: 'Ship it', status: 'pending' }]
    const set = await stage(t, { planTool: true, allow: PLAN_TOOL, side: () => ({ text: FINISHED }) })
    set.model.script('#go', [plan({ items }), ...moves.map(plan), set.held().reply])
    set.model.script('#aside', [says('It is a quarter past nine.')])
    set.model.script('#again', [plan({ advance: true }), says('It is built.')])
    set.session.say(REQUEST)
    await set.reaches(1 + moves.length)
    await set.session.interrupt()
    await set.session.reads('⏹️ I stopped before finishing ○ Build it ○ Test it ○ Ship it')
    return set
  }

  test('a stopped desktop plan moves on from the step it stopped at', async t => {
    const set = await stoppedPlan(t)
    set.session.say('what time is it #aside')
    await set.session.reads('💬 Ready for your message')
    set.session.say('carry on with the plan #again')
    await set.session.reads('⏸️ Not done. Work is left ✓ Build it ▶ Test it ○ Ship it')
  })

  const goesOnAfterStop = async (t, { steps, stopped, again }) => {
    const items = [{ content: 'Build it', status: 'in_progress' }, { content: 'Ship it', status: 'pending' }]
    const set = await stage(t, { planTool: true, tasks: 'task', allow: `${PLAN_TOOL},Bash,TaskCreate,TaskUpdate`, side: () => ({ text: FINISHED }) })
    set.model.script('#go', [plan({ items }), ...steps, set.held().reply])
    set.model.script('#again', [...again, says('It is built and shipped.')])
    set.session.say(REQUEST)
    await set.reaches(1 + steps.length)
    await set.session.interrupt()
    await set.session.reads(`⏹️ I stopped before finishing ${stopped}`)
    set.session.say('carry on with the plan #again')
    return set
  }

  test('a plan stopped while a task held it finishes when the agent goes on', async t => {
    const set = await goesOnAfterStop(t, { steps: [create('Fix the lint'), start('1')], stopped: '○ Build it ○ Ship it ○ Fix the lint', again: [mark('1', 'completed'), plan({ advance: true })] })
    await set.session.reads('✅ Fully done. Nothing is left ✓ Build it ✓ Ship it ✓ Fix the lint')
  })

  test('a stopped plan finishes when the agent checks off its last step first', async t => {
    const set = await goesOnAfterStop(t, { steps: [calls(bash('echo hi', 'Look around'))], stopped: '○ Build it ○ Ship it', again: [plan({ done: [2] })] })
    await set.session.reads('✅ Fully done. Nothing is left ✓ Build it ✓ Ship it')
  })

  test('moving a stopped plan on leaves a step the agent had left open', async t => {
    const set = await stoppedPlan(t, { start: 2 })
    set.session.say('carry on with the plan #again')
    await set.session.reads('⏸️ Not done. Work is left ▶ Build it ✓ Test it ○ Ship it')
  })

  test('a new task after a stopped plan leaves the old steps off the row and never reads fully done', async t => {
    const set = await stoppedTasks(t)
    set.model.script('#aside', [create('Fix the footer'), mark('3', 'completed'), says('The footer is fixed.')])
    set.session.say('fix the footer first #aside')
    await set.session.reads('💬 Ready for your message ✓ Fix the footer')
  })
})
