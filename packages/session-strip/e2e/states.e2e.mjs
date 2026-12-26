import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { describe, test } from 'node:test'

import { record } from '../hooks/journal.ts'
import { EMPTY_JOURNAL } from '../hooks/steps.ts'
import { FINISHED, LEFT } from '../hooks/strip.ts'
import { PLUGIN, buttonsIn, cleanups, movesIn, nodesOf, restIn, sleep, textIn, until } from './session.mjs'
import { CURRENT, agent, ask, bash, calls, read, reload, says, stage, todos, watched, write } from './stage.mjs'
import { hasTmux, startTerminal } from './terminal.mjs'
import { gate, startModel } from './model.mjs'

const ROW = {
  ready: '💬 Ready for your message',
  working: '⚙️ I am working',
  needs: '✋ I need you',
  stopped: '⏹️ I stopped before finishing',
  left: '⏸️ Not done. Work is left',
  checking: '👀 Checking whether I am done',
  unknown: '❔ I stopped. I could not tell whether I am done',
  done: '✅ Fully done. Nothing is left',
}
const STUCK = '⚠️ Stuck on:'
const WORKING = { isWorking: true }
const REQUEST = 'rebuild checkout #go'
const judged = label => () => ({ text: label })

async function turn(t, replies, options = {}) {
  const set = await stage(t, { side: judged(FINISHED), ...options })
  set.model.script('#go', replies)
  await set.session.ask(REQUEST)
  return set
}

async function heldCheck(t, options = {}) {
  const verdict = gate()
  const set = await turn(t, [says('Merged.')], { side: () => ({ hold: verdict.wait, text: FINISHED }), ...options })
  await set.session.reads(ROW.checking)
  return { set, verdict }
}

const OLD_STRIP = `import { atom, update } from 'claude-code'
import type { Register } from 'claude-code'

const state = atom({ plugin: 'session-strip', key: 'state' } as const, { steps: [], ask: '', isStopped: false }, { shape: 'state-1' })

export const register: Register = on => {
  on('turn.complete', async ($, e, next) => {
    await update($, state, () => ({ steps: [{ id: '1', content: 'Kept from before', status: 'pending' }], ask: 'Keep the old colors?', isStopped: false }))
    return next(e)
  })
}
`

const oldSteps = (...steps) => `import { atom, update } from 'claude-code'
import type { Register } from 'claude-code'

const state = atom({ plugin: 'session-strip', key: 'state' } as const, { steps: [], ask: '', waits: 0, outcome: 'none' }, { shape: 'state-2' })
const steps = ${JSON.stringify(steps.map(([content, status], index) => ({ id: String(index + 1), content, status })))}

export const register: Register = on => {
  on('turn.complete', async ($, e, next) => {
    await update($, state, () => ({ steps, ask: '', waits: 0, waitingOn: '', outcome: 'done' }))
    return next(e)
  })
}
`

const oldRecord = (...steps) => {
  const planned = record(EMPTY_JOURNAL, { kind: 'planned', items: steps.map(([title, status]) => ({ title, status })), isTodoList: false })
  return oldSteps(...steps)
    .replace('const steps', `const journal = atom({ plugin: 'session-strip', key: 'journal' } as const, ${JSON.stringify(EMPTY_JOURNAL)}, { shape: 'journal-2' })\nconst steps`)
    .replace('    return next(e)', `    await update($, journal, () => (${JSON.stringify(planned)}))\n    return next(e)`)
}

describe('live strip', { concurrency: 8 }, () => {
  test('the terminal draws the headline above the prompt', { skip: !hasTmux() }, async t => {
    const defer = cleanups(t)
    const terminal = await startTerminal({ defer, model: await startModel(defer) })
    await terminal.shows(/^💬 Ready for your message(\s+\[-\])?$/m)
  })

  test('before any work it reads ready, and a survey hides it', async t => {
    const set = await stage(t)
    assert.equal(await set.session.row(), ROW.ready)
    assert.equal(await set.session.row({ props: { hasSurvey: true } }), '')
  })

  test('a running turn reads working', async t => {
    const set = await stage(t)
    const stop = set.held()
    set.model.script('#go', [stop.reply])
    set.session.say(REQUEST)
    await set.session.reads(ROW.working, WORKING)
    stop.open()
    await set.session.turnEnds(1)
  })

  test('a question from the agent reads I need you until it is answered', async t => {
    const set = await stage(t)
    const question = 'Which color do you want?'
    set.model.script('#go', [calls(ask(question))])
    set.session.say(REQUEST)
    await until('the question', () => set.session.permissions[0])
    await set.session.reads(`${ROW.needs} → ${question}`, WORKING)
    const [permission] = set.session.permissions
    set.session.respond(permission, { behavior: 'allow', updatedInput: { ...permission.request.input, answers: { [question]: 'Red' } } })
    await set.session.turnEnds(1)
    await set.session.reads(`${ROW.unknown} Continue`)
  })

  test('pressing I need you shows the whole question and pressing it again folds it back', async t => {
    const set = await stage(t)
    const question = 'Before we ship the updated checkout flow to everyone, should I keep the older summary banner visible for people who still use the saved draft link?'
    set.model.script('#go', [calls(ask(question))])
    set.session.say(REQUEST)
    await until('the question', () => set.session.permissions[0])
    const clipped = restIn(await set.session.drawn((_, tree) => restIn(tree).startsWith(`${ROW.needs} → `), WORKING))
    assert.ok(!clipped.includes(question), clipped)
    const opened = restIn(await set.session.pressKey('needs', 0, WORKING))
    assert.equal(opened, `${ROW.needs} → ${question}`)
    const closed = restIn(await set.session.pressKey('needs', 0, WORKING))
    assert.equal(closed, clipped)
  })

  test('a closing question stays through background news and clears on a reply', async t => {
    const set = await stage(t)
    const untilReleased = 'for i in $(seq 600); do [ -e release ] && break; sleep 0.05; done'
    set.model.script('#go', [calls(bash(untilReleased, 'Run the build', { run_in_background: true })), says('Which one should I ship?')])
    set.model.script('#reply', [set.held().reply])
    await set.session.ask(REQUEST)
    fs.writeFileSync(set.file('release'), '')
    await set.session.turnEnds(2)
    assert.equal(await set.session.row(), `${ROW.needs} → Which one should I ship?`)
    set.session.say('the first one #reply')
    await set.session.reads(ROW.working, WORKING)
  })

  test('a permission box reads I need you and names the action until it is answered', async t => {
    const set = await stage(t, { allow: 'Read' })
    set.model.script('#go', [calls(bash('touch made', 'Make the marker')), says('Made it.')])
    set.session.say(REQUEST)
    await until('the box', () => set.session.permissions[0])
    await set.session.reads(`${ROW.needs} → Permission needed: Make the marker`, WORKING)
    const [permission] = set.session.permissions
    set.session.respond(permission, { behavior: 'allow', updatedInput: permission.request.input })
    await set.session.turnEnds(1)
    await set.session.reads(`${ROW.unknown} Continue`)
  })

  test("a helper's box names the helper's action while the agent runs its own", async t => {
    const set = await stage(t, { allow: 'Agent,Bash(sleep *)' })
    const helper = agent('Trace the triggers', 'SUB1 trace', { run_in_background: true })
    set.model.script('#go', [calls(helper), calls(bash('sleep 20', 'Run the long build'))])
    const asks = set.held(calls(bash('touch made', 'Make the marker')))
    set.model.script('SUB1', [asks.reply])
    set.session.say(REQUEST)
    await set.reaches(1)
    await sleep(1_000)
    asks.open()
    await until('the box', () => set.session.permissions[0])
    await set.session.reads(`${ROW.needs} → Permission needed: Make the marker`, WORKING)
  })

  test('two boxes at once name neither, and the one left is named once the other is answered', async t => {
    const set = await stage(t, { allow: 'Agent' })
    const helper = (name, prompt) => agent(name, prompt, { run_in_background: true })
    set.model.script('#go', [calls(helper('One', 'SUB1 go'), helper('Two', 'SUB2 go')), set.held().reply])
    set.model.script('SUB1', [calls(bash('touch first', 'Make the first')), set.held().reply])
    set.model.script('SUB2', [calls(bash('touch second', 'Make the second')), set.held().reply])
    set.session.say(REQUEST)
    await until('both boxes', () => set.session.permissions.length === 2)
    await set.session.reads(`${ROW.needs} → Permission needed`, WORKING)
    const [answered, left] = set.session.permissions
    set.session.respond(answered, { behavior: 'allow', updatedInput: answered.request.input })
    await set.session.reads(`${ROW.needs} → Permission needed: ${left.request.input.description}`, WORKING)
  })

  const boxesAtOnce = async (t, first, second) => {
    const set = await stage(t, { allow: 'Agent' })
    const helper = (name, prompt) => agent(name, prompt, { run_in_background: true })
    set.model.script('#go', [calls(helper('One', 'SUB1 go'), helper('Two', 'SUB2 go')), set.held().reply])
    set.model.script('SUB1', [calls(first), set.held().reply])
    set.model.script('SUB2', [calls(second), set.held().reply])
    set.session.say(REQUEST)
    await until('both boxes', () => set.session.permissions.length === 2)
    return set
  }
  const boxOn = (set, tool) => set.session.permissions.find(({ request }) => request.tool_name === tool)
  const accept = (set, permission, extra = {}) => set.session.respond(permission, { behavior: 'allow', updatedInput: { ...permission.request.input, ...extra } })

  test('the box left open is named while the accepted command still runs', async t => {
    const untilReleased = 'for i in $(seq 600); do [ -e release ] && break; sleep 0.05; done; touch first'
    const set = await boxesAtOnce(t, bash(untilReleased, 'Make the first'), write('made.txt'))
    accept(set, boxOn(set, 'Bash'))
    await set.session.reads(`${ROW.needs} → Permission needed: Write made.txt`, WORKING)
    fs.writeFileSync(set.file('release'), '')
  })

  test('the box left open is named once a file given by a short path is written', async t => {
    const set = await boxesAtOnce(t, write('made.txt'), bash('touch second', 'Make the second'))
    accept(set, boxOn(set, 'Write'))
    await set.session.reads(`${ROW.needs} → Permission needed: Make the second`, WORKING)
  })

  test('the box left open is named once a file in the home folder is written', async t => {
    const set = await boxesAtOnce(t, write('~/made.txt'), bash('touch second', 'Make the second'))
    accept(set, boxOn(set, 'Write'))
    await set.session.reads(`${ROW.needs} → Permission needed: Make the second`, WORKING)
  })

  test("a helper's box is named once the agent's question is answered", async t => {
    const set = await stage(t, { allow: 'Agent' })
    const question = 'Which color do you want?'
    set.model.script('#go', [calls(agent('One', 'SUB1 go', { run_in_background: true })), calls(ask(question)), set.held().reply])
    set.model.script('SUB1', [calls(bash('touch made', 'Make the marker')), set.held().reply])
    set.session.say(REQUEST)
    await until('both boxes', () => set.session.permissions.length === 2)
    accept(set, boxOn(set, 'AskUserQuestion'), { answers: { [question]: 'Red' } })
    await set.session.reads(`${ROW.needs} → Permission needed: Make the marker`, WORKING)
  })

  test('a command refused twice reads working again once it is allowed and passes', async t => {
    const set = await stage(t, { allow: 'Edit' })
    fs.writeFileSync(set.file('../home/notes.txt'), 'notes')
    const look = bash('cat ../home/notes.txt', 'Look at the host name')
    set.model.script('#go', [calls(look), calls(look), calls(look), set.held().reply])
    set.session.say(REQUEST)
    for (const [at, answer] of ['deny', 'deny', 'allow'].entries()) {
      const permission = await until(`box ${at + 1}`, () => set.session.permissions[at])
      if (answer === 'allow') await set.session.reads(`${ROW.needs} → Permission needed: Look at the host name`, WORKING)
      set.session.respond(permission, answer === 'allow' ? { behavior: 'allow', updatedInput: permission.request.input } : { behavior: 'deny', message: 'Not now' })
    }
    await set.reaches(3)
    await set.session.reads(ROW.working, WORKING)
  })

  test('a look refused twice reads working again once another look passes', async t => {
    const set = await stage(t, { allow: 'Read' })
    const look = bash('cat /etc/hostname', 'Look at the host name')
    fs.writeFileSync(set.file('notes.txt'), 'notes')
    set.model.script('#go', [calls(look), calls(look), calls(read(set.file('notes.txt'))), set.held().reply])
    set.session.say(REQUEST)
    for (const at of [0, 1]) {
      const permission = await until(`box ${at + 1}`, () => set.session.permissions[at])
      set.session.respond(permission, { behavior: 'deny', message: 'Not now' })
    }
    await set.reaches(3)
    await set.session.reads(ROW.working, WORKING)
  })

  test('a box keeps its name while an allowed call on a file of the same name runs', async t => {
    const set = await stage(t, { allow: 'Agent' })
    fs.writeFileSync(set.file('package.json'), '{}')
    set.model.script('#go', [calls(read('/other/package.json'), read(set.file('package.json'))), set.held().reply])
    set.session.say(REQUEST)
    await until('the box', () => set.session.permissions[0])
    await sleep(2_000)
    await set.session.reads(`${ROW.needs} → Permission needed: Read package.json`, WORKING)
  })

  test('a box keeps its name while an allowed call on a home file of the same name runs', async t => {
    const set = await stage(t, { allow: 'Agent,Read(~/**)' })
    set.model.script('#go', [calls(read('/other/package.json'), read('~/package.json')), set.held().reply])
    set.session.say(REQUEST)
    await until('the box', () => set.session.permissions[0])
    await sleep(2_000)
    await set.session.reads(`${ROW.needs} → Permission needed: Read package.json`, WORKING)
  })

  const failing = bash('ls /no/such/place', 'Run the tests')
  const stuckAfter = async (t, ...before) => {
    const set = await stage(t)
    const stop = set.held()
    set.model.script('#go', [...before.map(step => calls(step)), stop.reply])
    set.session.say(REQUEST)
    await set.reaches(before.length)
    return { set, stop }
  }

  test('one failure still reads working', async t => {
    const { set } = await stuckAfter(t, failing)
    await set.session.reads(ROW.working, WORKING)
  })

  test('the same command failing twice reads stuck on it until the turn ends', async t => {
    const { set, stop } = await stuckAfter(t, failing, failing)
    await set.session.reads(`${STUCK} Run the tests Try another way`, WORKING)
    stop.open()
    await set.session.turnEnds(1)
    await set.session.reads(`${ROW.unknown} Continue`)
  })

  test('pressing Stuck opens the failing action and pressing it again closes it', async t => {
    const { set } = await stuckAfter(t, failing, failing)
    await set.session.reads(`${STUCK} Run the tests Try another way`, WORKING)
    const opened = restIn(await set.session.pressKey('stuck', 0, WORKING))
    assert.ok(opened.includes('✕ Run the tests failed'), opened)
    assert.ok(opened.includes('✕ Close'), opened)
    const closed = restIn(await set.session.pressKey('stuck', 0, WORKING))
    assert.equal(closed, `${STUCK} Run the tests Try another way`)
  })

  test('the same command failing again after another run passed reads stuck', async t => {
    const { set } = await stuckAfter(t, failing, bash('touch made', 'Make the marker'), failing)
    await set.session.reads(`${STUCK} Run the tests Try another way`, WORKING)
  })

  test('a run that passes after two failures reads working again', async t => {
    const { set } = await stuckAfter(t, failing, failing, bash('touch made', 'Make the marker'))
    await set.session.reads(ROW.working, WORKING)
  })

  test('two different things failing once each reads working', async t => {
    const { set } = await stuckAfter(t, failing, bash('ls /no/other/place', 'Run the build'))
    await set.session.reads(ROW.working, WORKING)
  })

  test('two tools failing once each on the same thing reads working', async t => {
    const { set } = await stuckAfter(t, { name: 'Grep', input: { pattern: 'x', path: '/no/such/folder' } }, { name: 'Glob', input: { pattern: 'x', path: '/no/such/folder' } })
    await set.session.reads(ROW.working, WORKING)
  })

  test('a file that could not be read reads working again once another is read', async t => {
    const missing = read('/no/such/file')
    const { set } = await stuckAfter(t, missing, missing, bash('echo found', 'Look elsewhere'))
    await set.session.reads(ROW.working, WORKING)
  })

  test('a failure from the last turn never reads stuck in the next', async t => {
    const set = await stage(t)
    set.model.script('#go', [calls(failing), calls(failing), says('It keeps failing.')])
    await set.session.ask(REQUEST)
    const stop = set.held()
    set.model.script('#again', [calls(todos(['Try another way', 'in_progress'])), stop.reply])
    set.session.say('go on #again')
    await set.reaches(1, '#again')
    await sleep(500)
    const row = await set.session.row(WORKING)
    assert.ok(row.startsWith(ROW.working), row)
  })

  test('an interrupted turn reads stopped', async t => {
    const set = await stage(t)
    set.model.script('#go', [calls(todos(['Rebuild the login', 'in_progress'])), set.held().reply])
    set.session.say(REQUEST)
    await set.reaches(1)
    await set.session.interrupt()
    await set.session.reads(`${ROW.stopped} Continue`)
    await set.session.moves('○ Rebuild login')
  })

  test('a turn that ends on an error reads stopped', async t => {
    const set = await turn(t, [{ status: 400 }])
    await set.session.reads(`${ROW.stopped} Continue`)
  })

  async function drawerText(set, options = {}) {
    const tree = await set.session.drawn((_, drawn) => buttonsIn(drawn, 'move:').length > 0, options, 'moves drawn')
    const parts = []
    for (let index = 0; index < buttonsIn(tree, 'move:').length; index += 1) {
      parts.push(restIn(await set.session.pressKey('move:', index, { ...options, rows: 60 })))
    }
    return parts.join(' | ')
  }

  test('steps left read not done even under a finished verdict', async t => {
    const set = await turn(t, [calls(todos(['Build it', 'in_progress'], ['Ship it', 'pending']))])
    await set.session.reads(`${ROW.left} Continue`)
    await set.session.moves('○ Build it ○ Ship it')
  })

  test('a closing message judged unfinished reads not done', async t => {
    const set = await turn(t, [says('The checks are still running.')], { side: judged(LEFT) })
    await set.session.reads(`${ROW.left} Continue`)
  })

  test('a closing message judged finished reads fully done and checks off the last plan step', async t => {
    const items = [{ content: 'Build it', status: 'completed' }, { content: 'Ship it', status: 'in_progress' }]
    const set = await turn(t, [calls({ name: 'mcp__ccd_turn__update_plan', input: { items } }), says('Merged.')], { planTool: true, allow: 'mcp__ccd_turn__update_plan' })
    await set.session.reads(ROW.done)
    await set.session.moves('✓ Build it ✓ Ship it')
  })

  test('a verdict the classifier cannot give reads could not tell', async t => {
    const set = await turn(t, [says('Merged.')], { side: judged('perhaps') })
    await set.session.reads(`${ROW.unknown} Continue`)
  })

  test('the strip says it is checking until the verdict lands', async t => {
    const { set, verdict } = await heldCheck(t)
    verdict.open()
    await set.session.reads(ROW.done)
  })

  test('code saved during the check reloads and reads could not tell', async t => {
    const { set } = await heldCheck(t, watched(CURRENT))
    await reload(set, `${CURRENT}\n`)
    await set.session.reads(`${ROW.unknown} Continue`)
  })

  test('steps and a question kept by an earlier copy are carried over', async t => {
    const set = await turn(t, [says('Saved.')], watched(OLD_STRIP))
    await reload(set, CURRENT)
    await set.session.reads(`${ROW.needs} → Keep the old colors?`)
    await set.session.moves('○ Kept from before')
    const open = restIn(await set.session.pressKey('move:', 0))
    assert.ok(open.includes('○ Kept from before'), open)
  })

  test('the todo list shows each step with its mark', async t => {
    const long = 'Read the notes on how people sign in and list every page that still links to the old form'
    const set = await turn(t, [calls(todos([long, 'completed'], ['Build it', 'in_progress'], ['Ship it', 'pending']))])
    await set.session.reads(ROW.working, WORKING)
    await set.session.moves('✓ Read notes ○ Build it ○ Ship it')
    const first = restIn(await set.session.pressKey('move:', 0))
    assert.ok(first.includes(`✓ ${long}`), first)
    const second = restIn(await set.session.pressKey('move:', 1))
    assert.ok(second.includes('○ Build it'), second)
    const third = restIn(await set.session.pressKey('move:', 2))
    assert.ok(third.includes('○ Ship it'), third)
  })

  test('the todo list fills the moves with their marks, and an opened move shows a long step whole', async t => {
    const long = 'Read the notes on how people sign in and list every page that still links to the old form'
    const set = await stage(t)
    set.model.script('#go', [calls(todos([long, 'completed'], ['Build it', 'in_progress'], ['Ship it', 'pending'])), set.held().reply])
    set.session.say(REQUEST)
    await set.reaches(1, '#go')
    await set.session.drawn((_, tree) => movesIn(tree).startsWith('✓ Read notes ▶ Build it ○ Ship it'), WORKING)
    const open = restIn(await set.session.pressKey('move:', 0, WORKING))
    assert.ok(open.endsWith(`✓ ${long} ✕ Close`), open)
  })

  const createTask = subject => ({ name: 'TaskCreate', input: { subject, description: subject } })
  const updateTask = (taskId, status, extra = {}) => ({ name: 'TaskUpdate', input: { taskId, status, ...extra } })

  test('the task tools fill and move the list', async t => {
    const set = await turn(t, [calls(createTask('Build it')), calls(createTask('Ship it')), calls(updateTask('1', 'completed')), calls(updateTask('2', 'in_progress'))], { side: judged(LEFT), tasks: 'task' })
    await set.session.reads(ROW.working, WORKING)
    await set.session.moves('✓ Build it ○ Ship it')
  })

  test('the task tools rename and delete steps and keep one under way', async t => {
    const steps = [createTask('Build it'), createTask('Test it'), createTask('Ship it'), updateTask('1', 'in_progress'), updateTask('2', 'in_progress', { subject: 'Test it twice' }), updateTask('3', 'deleted'), updateTask('9', 'in_progress', { subject: 'No such task' })]
    const set = await turn(t, steps.map(step => calls(step)), { tasks: 'task' })
    await set.session.reads(`${ROW.left} Continue`)
    await set.session.moves('○ Build it ○ Test it twice')
  })

  test('steps ticked off when it read done stay ticked through thanks and new work', async t => {
    const set = await turn(t, [calls({ name: 'mcp__ccd_turn__update_plan', input: { items: [{ content: 'Build it', status: 'in_progress' }] } }), says('Merged.')], { tasks: 'task', planTool: true, allow: 'mcp__ccd_turn__update_plan,TaskCreate' })
    await set.session.reads(ROW.done)
    await set.session.moves('✓ Build it')
    set.model.script('#thanks', [says('Glad it helped.')])
    await set.session.ask('thanks #thanks')
    await set.session.reads(ROW.done)
    await set.session.moves('✓ Build it')
    set.model.script('#next', [calls(createTask('Write the notes')), says('Started.')])
    await set.session.ask('write the release notes for Friday #next')
    await set.session.reads(`${ROW.left} Continue`)
    await set.session.moves('○ Write notes')
  })

  test('a step kept by an earlier copy can still be finished', async t => {
    const set = await turn(t, [calls(createTask('Kept from before')), says('Saved.')], { ...watched(OLD_STRIP), tasks: 'task' })
    await reload(set, CURRENT)
    set.model.script('#finish', [calls(updateTask('1', 'completed')), says('Merged.')])
    await set.session.ask('finish it #finish')
    await set.session.reads(ROW.done)
    await set.session.moves('✓ Kept from before')
  })

  test('a task still in progress keeps the strip off green when the closing message reads finished', async t => {
    const set = await turn(t, [calls(createTask('Build it')), calls(createTask('Wait for the worker')), calls(updateTask('1', 'completed')), calls(updateTask('2', 'in_progress')), says('Merged.')], { tasks: 'task' })
    await set.session.reads(`${ROW.left} Continue`)
    await set.session.moves('✓ Build it ○ Wait for worker')
  })

  test('a todo still in progress keeps the strip off green when the closing message reads finished', async t => {
    const set = await turn(t, [calls(todos(['Build it', 'completed'], ['Wait for the worker', 'in_progress'])), says('Merged.')])
    await set.session.reads(`${ROW.left} Continue`)
    await set.session.moves('✓ Build it ○ Wait for worker')
  })

  test('a todo with the words of a plan step stays open when the closing message reads finished', async t => {
    const plan = calls({ name: 'mcp__ccd_turn__update_plan', input: { items: [{ content: 'Report', status: 'in_progress' }] } })
    const set = await turn(t, [plan, calls(todos(['Report', 'in_progress'])), says('Merged.')], { planTool: true, allow: 'mcp__ccd_turn__update_plan,TodoWrite' })
    await set.session.reads(`${ROW.left} Continue`)
    await set.session.moves('○ Report')
  })

  test('reading the task list leaves a plan step the agent left open unmarked', async t => {
    const plan = input => calls({ name: 'mcp__ccd_turn__update_plan', input })
    const items = [{ content: 'Build it', status: 'in_progress' }, { content: 'Ship it', status: 'pending' }]
    const set = await turn(t, [plan({ items }), plan({ start: 2 }), plan({ done: [2] }), calls({ name: 'TaskList', input: {} }), says('Merged.')], { tasks: 'task', planTool: true, allow: 'mcp__ccd_turn__update_plan,TaskList' })
    await set.session.reads(`${ROW.left} Continue`)
    await set.session.moves('○ Build it ✓ Ship it')
  })

  test('a task gives the mark back only to the plan step it interrupted', async t => {
    const plan = input => calls({ name: 'mcp__ccd_turn__update_plan', input })
    const settings = { tasks: 'task', planTool: true, allow: 'mcp__ccd_turn__update_plan,TaskCreate,TaskUpdate' }
    const tested = [calls(createTask('Test it')), calls(updateTask('1', 'in_progress')), calls(updateTask('1', 'completed')), says('Merged.')]
    const items = [{ content: 'Build it', status: 'in_progress' }, { content: 'Ship it', status: 'pending' }]
    const set = await turn(t, [plan({ items }), plan({ start: 2 }), plan({ done: [2] }), ...tested], settings)
    await set.session.reads(`${ROW.left} Continue`)
    const open = await drawerText(set)
    assert.ok(open.includes('○ Build it'), open)
    assert.ok(open.includes('✓ Ship it'), open)
    assert.ok(open.includes('✓ Test it'), open)
  })

  test('moving the plan on during a task checks off only the step the task interrupted', async t => {
    const plan = input => calls({ name: 'mcp__ccd_turn__update_plan', input })
    const settings = { tasks: 'task', planTool: true, allow: 'mcp__ccd_turn__update_plan,TaskCreate,TaskUpdate' }
    const items = [{ content: 'Build it', status: 'in_progress' }, { content: 'Check it', status: 'pending' }, { content: 'Ship it', status: 'pending' }]
    const during = [calls(createTask('Test it')), calls(updateTask('1', 'in_progress')), plan({ advance: true }), calls(updateTask('1', 'completed')), says('Merged.')]
    const set = await turn(t, [plan({ items }), plan({ start: 3 }), ...during], settings)
    await set.session.reads(`${ROW.left} Continue`)
    const open = await drawerText(set)
    assert.ok(open.includes('○ Build it'), open)
    assert.ok(open.includes('○ Check it'), open)
    assert.ok(open.includes('✓ Ship it'), open)
    assert.ok(open.includes('✓ Test it'), open)
  })

  test('moving the plan on leaves a todo that came after it open', async t => {
    const plan = input => calls({ name: 'mcp__ccd_turn__update_plan', input })
    const items = [{ content: 'Build it', status: 'in_progress' }, { content: 'Report', status: 'pending' }]
    const set = await turn(t, [plan({ items }), calls(todos(['Wait for the worker', 'in_progress'])), plan({ advance: true }), says('Merged.')], { planTool: true, allow: 'mcp__ccd_turn__update_plan,TodoWrite' })
    await set.session.reads(`${ROW.left} Continue`)
    await set.session.moves('○ Wait for worker')
  })

  test('tasks made before the strip loaded are on the list', async t => {
    const set = await turn(t, [calls(createTask('Build it')), calls(createTask('Ship it')), says('Merged.')], { ...watched('export const register = () => {}\n'), tasks: 'task' })
    await reload(set, CURRENT)
    await set.session.reads(`${ROW.left} Continue`)
    await set.session.moves('○ Build it ○ Ship it')
    set.model.script('#again', [calls(updateTask('1', 'completed')), says('Merged.')])
    await set.session.ask('now build it #again')
    await set.session.reads(`${ROW.left} Continue`)
    await set.session.moves('✓ Build it ○ Ship it')
  })

  test('a plan from an older version stays beside a finished task, and still gets checked off', async t => {
    const before = [calls(createTask('Test it')), calls(updateTask('1', 'completed')), says('Merged.')]
    const set = await turn(t, before, { ...watched(oldSteps(['Deploy it', 'in_progress'], ['Verify it', 'pending'])), tasks: 'task', planTool: true, allow: 'mcp__ccd_turn__update_plan,TaskCreate,TaskUpdate' })
    await reload(set, CURRENT)
    await set.session.reads(`${ROW.left} Continue`)
    await set.session.drawn((_, drawn) => movesIn(drawn).includes('Deploy it') && movesIn(drawn).includes('Verify it'))
    const openBefore = await drawerText(set)
    assert.ok(openBefore.includes('○ Deploy it'), openBefore)
    assert.ok(openBefore.includes('○ Verify it'), openBefore)
    assert.ok(openBefore.includes('✓ Test it'), openBefore)
    await set.session.pressKey('close')
    set.model.script('#again', [calls({ name: 'mcp__ccd_turn__update_plan', input: { advance: true } }), says('Merged.')])
    await set.session.ask('go on #again')
    await set.session.reads(ROW.done)
    const openAfter = await drawerText(set)
    assert.ok(openAfter.includes('✓ Deploy it'), openAfter)
    assert.ok(openAfter.includes('✓ Verify it'), openAfter)
    assert.ok(openAfter.includes('✓ Test it'), openAfter)
  })

  test('a plan from an older version on its last step is checked off by the next finished turn', async t => {
    const set = await turn(t, [says('Merged.')], watched(oldSteps(['Build it', 'completed'], ['Report', 'in_progress'])))
    await reload(set, CURRENT)
    set.model.script('#again', [says('Merged.')])
    await set.session.ask('go on #again')
    await set.session.reads(ROW.done)
    await set.session.moves('✓ Build it ✓ Report')
  })

  test('a plan the last version recorded is checked off by the next finished turn', async t => {
    const set = await turn(t, [says('Merged.')], watched(oldRecord(['Build it', 'completed'], ['Report', 'in_progress'])))
    await reload(set, CURRENT)
    set.model.script('#again', [says('Merged.')])
    await set.session.ask('go on #again')
    await set.session.reads(ROW.done)
    await set.session.moves('✓ Build it ✓ Report')
  })

  const heldRead = {
    held: '',
    'held.cjs': "const fs = require('fs'); setInterval(() => fs.existsSync('held') || process.exit(0), 100)",
    '.claude/settings.json': JSON.stringify({ hooks: { PreToolUse: [{ matcher: 'TaskList', hooks: [{ type: 'command', command: 'node held.cjs' }] }] } }),
  }

  test('tasks from an older version finished during a slow read end on fully done', async t => {
    const set = await turn(t, [calls(createTask('Build it')), calls(createTask('Ship it')), says('Merged.')], { ...watched(oldSteps(['Build it', 'pending'], ['Ship it', 'pending'])), tasks: 'task', files: heldRead })
    await reload(set, CURRENT)
    set.model.script('#again', [calls(updateTask('1', 'completed')), calls(updateTask('2', 'completed')), says('Merged.')])
    await set.session.ask('finish both #again')
    fs.rmSync(set.file('held'))
    await set.session.reads(ROW.done)
    await set.session.moves('✓ Build it ✓ Ship it')
  })

  test('a slow read of earlier tasks keeps the strip checking until it lands', async t => {
    const set = await turn(t, [calls(createTask('Build it')), says('Merged.')], { ...watched('export const register = () => {}\n'), tasks: 'task', files: heldRead })
    await reload(set, CURRENT)
    set.model.script('#again', [says('Merged.')])
    await set.session.ask('anything else #again')
    await sleep(2_000)
    assert.equal(await set.session.row(), ROW.checking)
    fs.rmSync(set.file('held'))
    await set.session.reads(`${ROW.left} Continue`)
    await set.session.moves('○ Build it')
  })

  async function afterRefusedRead(t, code) {
    const files = {
      'refuse.cjs': `const fs = require('fs'); const code = ${code}; fs.writeFileSync('refused', ''); process.exit(code)`,
      '.claude/settings.json': JSON.stringify({ hooks: { PreToolUse: [{ matcher: 'TaskList', hooks: [{ type: 'command', command: 'node refuse.cjs' }] }] } }),
    }
    const set = await turn(t, [calls(createTask('Build it')), says('Merged.')], { ...watched('export const register = () => {}\n'), tasks: 'task', files })
    await reload(set, CURRENT)
    await until('refused', () => fs.existsSync(set.file('refused')))
    return set
  }

  test('a task the agent renames joins the list when a hook never lets the tasks be read', async t => {
    const set = await afterRefusedRead(t, '2')
    set.model.script('#again', [calls(updateTask('1', 'in_progress', { subject: 'Build it now' })), says('Merged.')])
    await set.session.ask('now build it #again')
    await set.session.reads(`${ROW.left} Continue`)
    await set.session.moves('○ Build it now')
  })

  test('a task the strip has not seen joins the list when the agent moves it', async t => {
    const set = await afterRefusedRead(t, 'fs.existsSync(\'refused\') ? 0 : 2')
    set.model.script('#again', [calls(updateTask('1', 'in_progress')), says('Merged.')])
    await set.session.ask('now build it #again')
    await set.session.reads(`${ROW.left} Continue`)
    await set.session.moves('○ Build it')
  })

  test("a helper's task joins the list when the agent moves it", async t => {
    const set = await stage(t, { side: judged(FINISHED), tasks: 'task' })
    set.model.script('#go', [calls(agent('Plan it', 'SUB1 plan', { run_in_background: false })), calls(updateTask('1', 'in_progress')), says('Merged.')])
    set.model.script('SUB1', [calls(createTask('Build it')), says('Planned.')])
    await set.session.ask(REQUEST)
    await set.session.reads(`${ROW.left} Continue`)
    await set.session.moves('○ Build it')
  })

  test('the desktop plan tool fills and advances the list', async t => {
    const plan = input => calls({ name: 'mcp__ccd_turn__update_plan', input })
    const items = [{ content: 'Build it', status: 'in_progress' }, { content: 'Test it', status: 'pending' }]
    const set = await turn(t, [plan({ items }), plan({ advance: true })], { side: judged(LEFT), planTool: true, allow: 'mcp__ccd_turn__update_plan' })
    await set.session.reads(ROW.working, WORKING)
    await set.session.moves('✓ Build it ○ Test it')
  })

  const refusals = set => set.session.messages.flatMap(message => (message.type === 'user' && Array.isArray(message.message.content) ? message.message.content : [])).filter(block => block.is_error).length

  test('a step list Claude Code refuses keeps the steps and does not read done', async t => {
    const set = await turn(t, [calls(todos(['Build it', 'in_progress'], ['Ship it', 'pending'])), calls({ name: 'TodoWrite', input: { todos: 'all' } }), says('Merged.')])
    assert.equal(refusals(set), 1)
    await set.session.reads(`${ROW.left} Continue`)
    await set.session.moves('○ Build it ○ Ship it')
  })

  test('task calls Claude Code refuses add, finish and delete nothing', async t => {
    const broken = [updateTask('1', 'completed', { addBlocks: 'all' }), updateTask('2', 'deleted', { addBlocks: 'all' }), { name: 'TaskCreate', input: { subject: 7, description: 'Test it' } }]
    const set = await turn(t, [calls(createTask('Build it')), calls(createTask('Ship it')), ...broken.map(each => calls(each)), says('Merged.')], { tasks: 'task' })
    assert.equal(refusals(set), broken.length)
    await set.session.reads(`${ROW.left} Continue`)
    await set.session.moves('○ Build it ○ Ship it')
  })

  test('a task a hook refuses to complete stays open', async t => {
    const hooks = { TaskCompleted: [{ hooks: [{ type: 'command', command: 'node refuse.cjs' }] }] }
    const files = { 'refuse.cjs': "process.stderr.write('the tests are red')\nprocess.exit(2)\n", '.claude/settings.json': JSON.stringify({ hooks }) }
    const set = await turn(t, [calls(createTask('Build it')), calls(updateTask('1', 'completed')), says('Merged.')], { tasks: 'task', files })
    assert.ok(set.model.asked.some(request => JSON.stringify(request.messages).includes('the tests are red')), 'the hook refused')
    await set.session.reads(`${ROW.left} Continue`)
    await set.session.moves('○ Build it')
  })

  test('a plan call the desktop refuses moves no step', async t => {
    const plan = input => calls({ name: 'mcp__ccd_turn__update_plan', input })
    const items = [{ content: 'Build it', status: 'in_progress' }, { content: 'Test it', status: 'pending' }]
    const set = await turn(t, [plan({ items }), plan({ items: 'all', advance: true }), says('Merged.')], { planTool: true, allow: 'mcp__ccd_turn__update_plan' })
    assert.equal(refusals(set), 1)
    await set.session.reads(`${ROW.left} Continue`)
    await set.session.moves('○ Build it ○ Test it')
  })

  test('a long list keeps the current step and counts the rest', async t => {
    const set = await turn(t, [calls(todos(...[1, 2, 3, 4, 5, 6].map(n => [`Step ${n}`, n === 4 ? 'in_progress' : 'pending'])))])
    await set.session.reads(ROW.working, { ...WORKING, rows: 4 })
    await set.session.moves('○ First part ○ Next part ○ Last part', { rows: 4 })
    const open = restIn(await set.session.pressKey('move:', 1))
    assert.ok(open.includes('○ Step 4'), open)
  })

  test("a helper's steps stay off the list", async t => {
    const set = await stage(t, { side: judged(LEFT) })
    set.model.script('#go', [calls(todos(['Build it', 'in_progress'])), calls(agent('Trace it', 'SUB1 trace', { run_in_background: false }))])
    set.model.script('SUB1', [calls(todos(['A step of the helper', 'in_progress'])), says('Traced.')])
    await set.session.ask(REQUEST)
    assert.ok(set.model.asked.some(request => /SUB1.*Todos have been modified/.test(JSON.stringify(request.messages))), 'the helper wrote its own list')
    await set.session.reads(ROW.working, WORKING)
    await set.session.moves('○ Build it')
  })

  const done = async (t, options = {}) => {
    const set = await turn(t, [says('Merged.')], { allow: 'mcp__ccd_session_mgmt__archive_session', ...options })
    await set.session.reads(options.archiveTool ? `${ROW.done} Archive` : ROW.done)
    return set
  }

  test('Archive shows when done, calls the tool and keeps the words', async t => {
    const set = await done(t, { archiveTool: 'accepts' })
    const pressed = restIn(await set.session.pressKey('archive'))
    assert.ok(pressed.startsWith(`${ROW.done} Archive`), pressed)
    await set.session.reads(`${ROW.done} Archive Archived self`)
  })

  const refused = async t => {
    const set = await done(t, { archiveTool: 'refuses' })
    await set.session.pressKey('archive')
    await set.session.reads(`${ROW.done} Archive This session is pinned`)
    return set
  }

  test('a refused Archive says why', refused)

  const rowsDrawn = tree => {
    const withoutMoves = node => (Array.isArray(node) ? node.filter(each => each?.props?.key !== 'moves').map(withoutMoves) : node?.children ? { ...node, children: withoutMoves(node.children) } : node)
    const rest = withoutMoves(tree)
    const texts = nodesOf(rest).filter(node => node.type === 'Text')
    assert.ok(texts.every(node => Number.isInteger(node.props?.maxLines) && node.props.maxLines >= 1))
    return buttonsIn(rest).length + texts.reduce((rows, node) => rows + node.props.maxLines, 0) + (movesIn(tree) ? 2 : 0)
  }

  const finishedSteps = async (t, archiveTool) => {
    const steps = calls(todos(['Build it', 'completed'], ['Test it', 'completed'], ['Ship it', 'completed']))
    const set = await turn(t, [steps, says('Merged.')], { allow: 'TodoWrite,mcp__ccd_session_mgmt__archive_session', archiveTool })
    await set.session.reads(`${ROW.done} Archive`)
    return set
  }

  test('a very long Archive answer is cut to the rows the strip has', async t => {
    const set = await finishedSteps(t, 'rambles')
    const tree = await set.session.pressKey('archive', 0, { rows: 6 })
    assert.match(textIn(tree), /Archive Reason 1 /)
    assert.ok(rowsDrawn(tree) <= 6, `drew ${rowsDrawn(tree)} rows of 6`)
  })

  test('with two rows the strip draws the headline and Archive, then the answer', async t => {
    const set = await finishedSteps(t, 'refuses')
    assert.equal(await set.session.row({ rows: 2 }), `${ROW.done} Archive`)
    const tree = await set.session.pressKey('archive', 0, { rows: 2 })
    assert.equal(textIn(tree), `${ROW.done} This session is pinned`)
    assert.ok(rowsDrawn(tree) <= 2, `drew ${rowsDrawn(tree)} rows of 2`)
  })

  test('the next turn clears what Archive answered', async t => {
    const set = await refused(t)
    set.model.script('#again', [set.held().reply])
    set.session.say('one more thing #again')
    await set.session.reads(ROW.working, WORKING)
  })

  test('there is no Archive button without the archive tool', async t => {
    const set = await done(t)
    assert.deepEqual(buttonsIn(await set.session.render()), [])
  })

  test('another strip in the same place is still drawn under this one', async t => {
    const set = await stage(t, {
      files: {
        'other-strip/.claude-plugin/plugin.json': JSON.stringify({ name: 'other-strip', version: '1.0.0', description: 'stand-in' }),
        'other-strip/hooks/hooks.json': JSON.stringify({ modules: ['./register.tsx'] }),
        'other-strip/hooks/register.tsx': "export const register = on => on('ui.render', { component: 'AbovePrompt' }, ($, e) => {\n  const { Text } = $.ui.resolve(e)\n  return <Text>another strip</Text>\n})\n",
      },
      pluginCopy: box => [PLUGIN, path.join(box.work, 'other-strip')],
    })
    assert.equal(await set.session.row(), `${ROW.ready} another strip`)
  })

  test('the vscode and mobile surfaces draw the headline', async t => {
    for (const surface of ['vscode', 'mobile']) {
      const set = await stage(t, { surface })
      assert.equal(await set.session.row(), ROW.ready, surface)
    }
  })
})
