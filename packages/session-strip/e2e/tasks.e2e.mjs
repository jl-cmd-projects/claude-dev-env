import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { describe, test } from 'node:test'

import { FINISHED } from '../hooks/strip.ts'
import { cleanups, sandbox, sleep, until } from './session.mjs'
import { startModel } from './model.mjs'
import { agent, calls, says, stage } from './stage.mjs'
import { hasTmux, startTerminal } from './terminal.mjs'

const DONE = '✅ Fully done. Nothing is left'
const LEFT = '⏸️ Not done. Work is left'
const PLAN = 'mcp__ccd_turn__update_plan'
const SLOW_MS = 20_000

const create = subject => ({ name: 'TaskCreate', input: { subject, description: subject } })
const move = (taskId, status) => ({ name: 'TaskUpdate', input: { taskId, status } })
const list = { name: 'TaskList', input: {} }
const plan = (...items) => ({ name: PLAN, input: { items: items.map(([content, status]) => ({ content, status })) } })
const advance = { name: PLAN, input: { advance: true } }
const nearlyDone = plan(['Build it', 'completed'], ['Report', 'in_progress'])
const inTurn = tools => [...tools.map(tool => calls(tool)), says('Merged.')]

const options = { side: () => ({ text: FINISHED }), tasks: 'task', planTool: true, allow: `${PLAN},TaskCreate,TaskUpdate,TaskList,Agent,Task,Bash` }
const hooked = (event, script) => ({
  'hook.cjs': script,
  '.claude/settings.json': JSON.stringify({ hooks: { [event]: [{ matcher: 'TaskList', hooks: [{ type: 'command', command: 'node hook.cjs' }] }] } }),
})

async function turn(t, tools, { helper = [], files } = {}) {
  const set = await stage(t, { ...options, files })
  set.model.script('#go', inTurn(tools))
  set.model.script('SUB1', inTurn(helper))
  await set.session.ask('rebuild checkout #go')
  return set
}

const helperRuns = agent('Do it', 'SUB1 do it', { run_in_background: false })

describe('live desktop: a plan and tasks share the strip', { concurrency: 8 }, () => {
  test('an open task beside a plan on its last step keeps the strip off green', async t => {
    const set = await turn(t, [nearlyDone, create('Wait for the worker')])
    await set.session.reads(`${LEFT} Continue`)
    await set.session.moves('✓ Build it ○ Report ○ Wait for worker')
  })

  test('a task under way beside a plan takes the mark from the plan step', async t => {
    const set = await turn(t, [nearlyDone, create('Test it'), create('Wait for the worker'), move('1', 'completed'), move('2', 'in_progress')])
    await set.session.reads(`${LEFT} Continue`)
    await set.session.moves('✓ Build it ○ Report ○ Wait for worker')
  })

  test('a plan whose tasks are finished is checked off by the closing message', async t => {
    const set = await turn(t, [nearlyDone, create('Test it'), move('1', 'in_progress'), move('1', 'completed')])
    await set.session.reads(DONE)
    await set.session.moves('✓ Build it ✓ Report ✓ Test it')
  })

  test('reading the tasks keeps every plan step', async t => {
    const set = await turn(t, [create('Test it'), create('Ship it'), move('1', 'completed'), move('2', 'completed'), plan(['Deploy it', 'in_progress'], ['Verify it', 'pending']), list])
    await set.session.reads(`${LEFT} Continue`)
    await set.session.moves('○ Deploy it ○ Verify it ✓ Ship it')
  })

  test('reading the tasks keeps a plan step with the same words as a task', async t => {
    const set = await turn(t, [plan(['Report', 'in_progress']), create('Report'), list])
    await set.session.reads(`${LEFT} Continue`)
    await set.session.moves('○ Report ○ Last part')
  })

  test('a new plan keeps an open task', async t => {
    const set = await turn(t, [create('Wait for the worker'), move('1', 'in_progress'), plan(['Report', 'in_progress'])])
    await set.session.reads(`${LEFT} Continue`)
    await set.session.moves('○ Report ○ Wait for worker')
  })

  test('a task a helper left open keeps the strip off green', async t => {
    const set = await turn(t, [helperRuns], { helper: [create('Build it')] })
    await set.session.reads(`${LEFT} Continue`)
    await set.session.moves('○ Build it')
  })

  test('a task a helper finished is finished on the strip', async t => {
    const set = await turn(t, [create('Build it'), move('1', 'in_progress'), helperRuns], { helper: [move('1', 'completed')] })
    await set.session.reads(DONE)
    await set.session.moves('✓ Build it')
  })

  test("a helper's own task leaves the agent's task under way", async t => {
    const set = await turn(t, [create('Fix checkout'), move('1', 'in_progress'), helperRuns], { helper: [create('Read logs'), move('2', 'in_progress'), move('2', 'completed')] })
    await set.session.reads(`${LEFT} Continue`)
    await set.session.moves('○ Fix checkout ✓ Read logs')
  })

  test("a step the agent finishes is ticked off while a helper's task is under way", async t => {
    const set = await turn(t, [plan(['Build it', 'in_progress'], ['Ship it', 'pending']), helperRuns, advance], { helper: [create('Read logs'), move('1', 'in_progress')] })
    await set.session.reads(`${LEFT} Continue`)
    await set.session.moves('✓ Build it ○ Ship it ○ Read logs')
  })

  test('a step the agent finishes is ticked off while its own task is under way', async t => {
    const set = await turn(t, [plan(['Build it', 'in_progress'], ['Ship it', 'pending']), create('Wait for the worker'), move('1', 'in_progress'), advance])
    await set.session.reads(`${LEFT} Continue`)
    await set.session.moves('✓ Build it ○ Ship it ○ Wait for worker')
  })

  test('a finished plan gives the mark back to the task under way', async t => {
    const set = await turn(t, [plan(['Build it', 'in_progress']), create('Write notes'), create('Wait for the worker'), move('2', 'in_progress'), advance])
    await set.session.reads(`${LEFT} Continue`)
    await set.session.moves('✓ Build it ○ Write notes ○ Wait for worker')
  })

  test('a finished plan leaves a task nobody started unmarked', async t => {
    const set = await turn(t, [plan(['Build it', 'in_progress']), create('Write notes'), advance])
    await set.session.reads(`${LEFT} Continue`)
    await set.session.moves('✓ Build it ○ Write notes')
  })

  test('a slow hook on reading tasks holds up neither the first turn nor a helper', async t => {
    const from = Date.now()
    await turn(t, [helperRuns], { helper: [create('Build it'), move('1', 'completed')], files: hooked('PreToolUse', `setTimeout(() => {}, ${SLOW_MS})`) })
    assert.ok(Date.now() - from < SLOW_MS / 2)
  })

  test('a task a helper left open shows when a hook refuses to read the tasks', async t => {
    const set = await turn(t, [helperRuns], { helper: [create('Build it')], files: hooked('PreToolUse', 'process.exit(2)') })
    await set.session.reads(`${LEFT} Continue`)
    await set.session.moves('○ Build it')
  })

  const HELD = "const fs = require('fs'); fs.appendFileSync('ran', '.'); const held = 'held' + fs.statSync('ran').size; setInterval(() => fs.existsSync(held) || process.exit(0), 100)"

  async function lateList(t, helper) {
    const set = await stage(t, { ...options, files: { ...hooked('PostToolUse', HELD), held2: '', held3: '' } })
    const reads = count => until(`read ${count}`, () => fs.existsSync(set.file('ran')) && fs.statSync(set.file('ran')).size >= count)
    await reads(1)
    await sleep(1_000)
    set.model.script('#go', [calls(helperRuns, list), says('Merged.')])
    set.model.script('SUB1', [calls(create('Open work')), ...helper, says('Made.')])
    set.session.say('rebuild checkout #go')
    await set.reaches(1, 'SUB1')
    await sleep(1_000)
    fs.rmSync(set.file('held2'))
    await reads(3)
    fs.writeFileSync(set.file('read'), '')
    await set.reaches(1 + helper.length, 'SUB1')
    fs.rmSync(set.file('held3'))
    return set
  }

  test('an older list that lands late does not drop a task a helper just made', async t => {
    const set = await lateList(t, [])
    await set.session.reads(`${LEFT} Continue`)
    await set.session.moves('○ The whole job')
  })

  test('a task a helper finishes during the read after an older list stays finished', async t => {
    const set = await lateList(t, [calls({ name: 'Bash', input: { command: 'until [ -f read ]; do sleep 0.1; done' } }), calls(move('1', 'completed'))])
    await set.session.reads(DONE)
    await set.session.moves('✓ The whole job')
  })

  test('going back to an earlier session with /resume shows its open task', { skip: !hasTmux() }, async t => {
    const defer = cleanups(t)
    const model = await startModel(defer)
    model.onSide(options.side)
    const box = sandbox(defer)
    model.script('#go', inTurn([create('Wait for the worker')]))
    model.script('#again', [says('Shipped.')])
    const terminal = await startTerminal({ defer, model, box, allow: 'TaskCreate', tasks: 'task' })
    const openTask = /Not done\. Work is left[^\n]*\n(?:.*\n){0,4}?\s*○ Wait for worker/
    await terminal.type('rebuild checkout #go')
    await terminal.shows(openTask)
    const [earlier] = fs.readdirSync(path.join(box.home, '.claude', 'projects'), { recursive: true }).filter(file => file.endsWith('.jsonl'))
    await terminal.type('/clear')
    await terminal.shows(/Ready for your message/)
    await terminal.type(`/resume ${path.basename(earlier, '.jsonl')}`)
    await terminal.shows(/Merged\./)
    await terminal.type('anything else #again')
    await terminal.shows(/Shipped\./)
    await terminal.gone(/I am working|Checking whether/)
    await terminal.shows(openTask)
  })
})
