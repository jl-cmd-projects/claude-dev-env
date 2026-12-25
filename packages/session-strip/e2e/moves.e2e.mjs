import assert from 'node:assert/strict'
import fs from 'node:fs'
import { describe, test } from 'node:test'

import { FINISHED, LEFT } from '../hooks/strip.ts'
import { gate, startModel } from './model.mjs'
import { buttonsIn, cleanups, movesIn, nodesOf, restIn, sandbox, sleep, textIn, until } from './session.mjs'
import { agent, ask, bash, calls, edit, read, says, stage, todos, write } from './stage.mjs'
import { hasTmux, startTerminal } from './terminal.mjs'

const WORKING = { isWorking: true }
const TALL = { ...WORKING, rows: 60 }
const WIDTHS = [140, 100, 71, 46, 30]
const REQUEST = 'Fix the signup form on phones. #go'
const GOAL = '⚑ Fix the signup form on phones'
const ACTS = '▶ Understand the request ○ Make the change ○ Check it works'
const PLAN = [['Find the bug', 'in_progress'], ['Rebuild the form', 'pending'], ['Test on phones', 'pending'], ['Tell the team', 'pending']]
const STEPS = '▶ Find the bug ○ Rebuild the form ○ Test on phones ○ Tell the team'

async function working(t, replies, { say = REQUEST, marker = '#go', ...options } = {}) {
  const set = await stage(t, options)
  set.model.script(marker, [...replies.map(reply => (typeof reply === 'function' ? reply(set) : reply)), set.held().reply])
  set.session.say(say)
  await set.reaches(replies.length, marker)
  return set
}

const SURFACES = ['desktop', 'vscode', 'mobile']
const barsIn = tree => nodesOf(tree).flatMap(node => (node.type === 'Box' && node.props?.backgroundColor) || [])

const unmarked = words => words.replace(/ ▾/g, '')

const looking = set => calls(read(set.file('form.ts')), bash('false', 'Run the tests'), edit(set.file('form.ts'), 'a', 'b'))
const kindled = (set, t) => {
  set.model.script('#go', [calls(todos(...PLAN)), looking(set), calls(agent('Trace it', 'SUB1 trace', { run_in_background: false })), set.held().reply])
  set.session.say(REQUEST)
  return set.reaches(3)
}
const dotsIn = tree => buttonsIn(tree, 'dot:')
const fadedIn = tree => dotsIn(tree).map(dot => dot.props.dimColor === true)

async function pressed(set, tree, index) {
  await set.session.press(dotsIn(tree)[index])
  return set.session.render(WORKING)
}

const stepping = (set, options) => async (tree, prefix, index = 0) => {
  const button = buttonsIn(tree, prefix)[index]
  assert.ok(button, `no ${prefix} in: ${textIn(tree)}`)
  await set.session.press(button)
  return set.session.render(options)
}

function keeps(before, after) {
  const left = unmarked(textIn(after)).split(' ')
  for (const word of unmarked(textIn(before)).split(' ')) {
    const at = left.indexOf(word)
    assert.ok(at !== -1, `"${word}" went from: ${textIn(after)}`)
    left.splice(at, 1)
  }
}

async function opened(set, index, options = TALL) {
  await set.session.drawn((_, tree) => movesIn(tree).includes('▶'), options)
  return set.session.pressKey('move:', index, options)
}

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

  test('the moves show only when no step makes way for them', async t => {
    const set = await working(t, [calls(todos(...PLAN))])
    await set.session.moves(`▶ Find bug ○ Rebuild form ○ Tell team ${GOAL}`, WORKING)
    for (const [columns, fits] of [[140, 8], [80, 9], [46, 10]])
      for (let rows = 2; rows <= 12; rows += 1) {
        const tree = await set.session.render({ ...WORKING, columns, rows })
        assert.equal(movesIn(tree) !== '', rows >= fits, `${columns} columns, ${rows} rows: ${textIn(tree)}`)
        if (rows >= 6) assert.equal(restIn(tree), `⚙️ I am working Finding bug ${STEPS}`)
      }
  })

  test('a finished verdict marks the moves that had work done, and no others', async t => {
    const plan = calls(todos(['Build it', 'completed'], ['Ship it', 'completed']))
    for (const [replies, moves] of [[[], GOAL], [[calls(bash('ls', 'List the pages'))], `✓ Understand the request ${GOAL}`], [[plan], `✓ Build it ✓ Ship it ${GOAL}`]]) {
      const set = await stage(t, { side: () => ({ text: FINISHED }) })
      set.model.script('#go', [...replies, says('Merged.')])
      await set.session.ask(REQUEST)
      await set.session.moves(moves)
    }
  })

  test('the current move stays marked while a question waits after the turn', async t => {
    const set = await stage(t)
    set.model.script('#go', [calls(todos(...PLAN)), says('Should I also change the desktop form?')])
    await set.session.ask(REQUEST)
    await set.session.moves(`▶ Find bug ○ Rebuild form ○ Tell team ${GOAL}`)
  })

  test('no move is current when only the last request asked for the plan', async t => {
    const old = [['Find the bug', 'completed'], ['Rebuild the form', 'completed'], ['Tell the team', 'pending']]
    for (const [plan, say, moves] of [
      [old, 'Write the release notes for the shop.', '✓ Find bug ✓ Rebuild form ○ Tell team ⚑ Write the release notes for the shop'],
      [old, '/fix the billing page for shops.', '✓ Find bug ✓ Rebuild form ○ Tell team ⚑ fix the billing page for shops'],
      [old.map(([title]) => [title, 'completed']), 'yes', `✓ Find bug ✓ Rebuild form ✓ Tell team ${GOAL}`],
    ]) {
      const set = await stage(t, { files: { '.claude/commands/fix.md': 'Fix this: $ARGUMENTS' } })
      set.model.script('#go', [calls(todos(...plan)), says('Shall I also rebuild the checkout page?')])
      set.model.script('#okay', [calls(bash('ls', 'List the pages')), set.held().reply])
      await set.session.ask(REQUEST)
      set.session.say(`${say} #okay`)
      await set.reaches(1, '#okay')
      await set.session.moves(moves, WORKING)
    }
  })

  test('a step the new request adds is current, never an old one', async t => {
    const task = subject => calls({ name: 'TaskCreate', input: { subject, description: subject } })
    const move = (taskId, status) => calls({ name: 'TaskUpdate', input: { taskId, status } })
    const set = await stage(t, { tasks: 'task' })
    set.model.script('#go', [task('Find the bug'), task('Rebuild the form'), move('1', 'completed'), says('Shall I tell the team too?')])
    set.model.script('#okay', [task('Collect the changes'), move('3', 'in_progress'), move('3', 'completed'), calls(bash('ls', 'List the pages')), set.held().reply])
    await set.session.ask(REQUEST)
    set.session.say('Write the release notes for the shop. #okay')
    await set.reaches(4, '#okay')
    await set.session.moves('✓ Find bug ○ Rebuild form ▶ Collect changes ⚑ Write the release notes for the shop', WORKING)
  })

  test('an old step in the same move as a new one is never the current one', async t => {
    const task = subject => calls({ name: 'TaskCreate', input: { subject, description: subject } })
    const move = (taskId, status) => calls({ name: 'TaskUpdate', input: { taskId, status } })
    const old = ['Find the bug', 'Rebuild the form', 'Test on phones', 'Tell the team']
    for (const more of [[], [move('5', 'in_progress'), move('5', 'completed'), calls(bash('ls', 'List the pages'))]]) {
      const set = await stage(t, { tasks: 'task' })
      set.model.script('#go', [...old.map(task), ...['1', '2', '3'].map(id => move(id, 'completed')), says('Shall I tell the team too?')])
      set.model.script('#okay', [task('Collect the changes'), ...more, set.held().reply])
      await set.session.ask(REQUEST)
      set.session.say('Write the release notes for the shop. #okay')
      await set.reaches(1 + more.length, '#okay')
      await set.session.moves('✓ Rebuild form ✓ Test on phones ▶ Collect changes ⚑ Write the release notes for the shop', WORKING)
    }
  })

  test('with no plan the moves tell looking, changing and checking apart', async t => {
    const change = calls(write('form.txt'))
    for (const [replies, moves] of [
      [[change, calls(bash('exit 1', 'Run the tests'))], `✓ Make the change ${GOAL}`],
      [[change, calls(bash('exit 1', 'Run the tests')), calls(write('page.txt'))], `✓ Make the change ${GOAL}`],
      [[calls(bash('touch seen', 'Read the server log'))], `✓ Understand the request ${GOAL}`],
      [[change, calls(bash('exit 1', 'Run the tests')), calls(bash('ls', 'Show git status'))], `✓ Make the change ${GOAL}`],
      [[change, calls(bash('exit 1', 'Run the tests')), calls(write('page.txt')), calls(bash('touch ok', 'Run the tests again'))], `✓ Make the change ✓ Check it works ${GOAL}`],
      [[calls(bash('touch seen', 'Summarize errors in the log'))], `✓ Understand the request ${GOAL}`],
      [[change, calls(bash('npm test || true', 'Run npm test'))], `✓ Make the change ✓ Check it works ${GOAL}`],
    ]) {
      const set = await stage(t, { side: () => ({ text: FINISHED }) })
      set.model.script('#go', [...replies, says('The signup form is done.')])
      await set.session.ask(REQUEST)
      await set.session.moves(moves)
    }
  })

  test('a yes to more work starts the moves again', async t => {
    const set = await stage(t)
    set.model.script('#go', [calls(write('form.txt')), calls(bash('true', 'Run the tests')), says('The form is fixed. Shall I also rebuild the checkout page?')])
    set.model.script('#yes', [calls(bash('ls', 'List the pages')), set.held().reply])
    await set.session.ask(REQUEST)
    set.session.say('yes #yes')
    await set.reaches(1, '#yes')
    await set.session.moves(`${ACTS} ${GOAL}`, WORKING)
  })

  test('the goal never asks for more than the person did', async t => {
    for (const [say, goal] of [
      ['Delete all photos in the folder from Easter 2019 on my phone.', ' ⚑ Delete all photos in the folder from Easter 2019 on my phone'],
      ["Delete the old accounts, but don't touch the admins.", ''],
      ["Delete all the test users. Don't touch the admin account.", ''],
      ['Delete the old invoices. Keep the ones from 2024.', ''],
      ['Remove all the old users but keep the admins.', ' ⚑ Remove all the old users but keep the admins'],
    ]) {
      const set = await working(t, [], { say: `${say} #go` })
      await set.session.moves(`${ACTS}${goal}`, WORKING)
    }
  })

  test('a check that failed has no finished bar piece once the change goes on', async t => {
    const set = await working(t, [calls(write('form.txt')), calls(bash('exit 1', 'Run the tests')), calls(write('page.txt'))])
    await set.reaches(3)
    const tree = await set.session.moves(`○ Understand the request ▶ Make the change ○ Check it works ${GOAL}`, WORKING)
    assert.equal(barsIn(tree).at(-1), 'promptBorder')
  })

  test('step titles in wide characters keep every step row on the screen', { skip: !hasTmux(), timeout: 120_000 }, async t => {
    const titles = ['ログイン画面の不具合を修正する作業を進める', 'フォームを作り直してスマホ対応にする', '電話で確認してからチームに報告する']
    const defer = cleanups(t)
    const model = await startModel(defer)
    const terminal = await startTerminal({ defer, model, box: sandbox(defer), columns: 100, rows: 26 })
    model.script('#go', [calls(todos(...titles.map((title, index) => [title, index === 0 ? 'in_progress' : 'pending']))), calls(bash('sleep 100', 'Build the site'))])
    await terminal.type(REQUEST)
    await terminal.shows(new RegExp(titles.map(title => `[▶○] ${title}`).join('[^]*')))
    assert.doesNotMatch(terminal.screen(), /↓ [0-9]+ more/)
  })

  test('a plan you stopped gives way to the moves of the next request', async t => {
    const set = await working(t, [calls(todos(...PLAN))])
    await set.session.drawn(words => words.includes('Finding bug'), WORKING)
    await set.session.interrupt()
    set.model.script('#okay', [set.held().reply])
    set.session.say('Write the release notes. #okay')
    await set.session.moves(`${ACTS} ⚑ Write the release notes`, WORKING)
  })

  for (const next of ['TodoWrite', 'task'])
    test(`a finished step of a plan you stopped is no part of the next request (${next})`, async t => {
      const set = await stage(t, next === 'task' ? { tasks: 'task' } : {})
      const plan = [['Find the bug', 'completed'], ['Rebuild the form', 'in_progress'], ['Test on phones', 'pending']]
      const tasks = [
        ...plan.map(([subject]) => calls({ name: 'TaskCreate', input: { subject, description: subject } })),
        calls({ name: 'TaskUpdate', input: { taskId: '1', status: 'completed' } }),
        calls({ name: 'TaskUpdate', input: { taskId: '2', status: 'in_progress' } }),
      ]
      const replies = next === 'task' ? tasks : [calls(todos(...plan))]
      set.model.script('#go', [...replies, set.held().reply])
      set.session.say(REQUEST)
      await set.reaches(replies.length, '#go')
      await set.session.drawn(words => words.includes('Rebuilding form'), WORKING)
      await set.session.interrupt()
      set.model.script('#okay', [set.held().reply])
      set.session.say('Write the release notes. #okay')
      await set.session.moves(`${ACTS} ⚑ Write the release notes`, WORKING)
      await set.session.drawn(words => words.includes('Writing release notes') && !words.includes('Finishing up'), WORKING)
    })

  test('with no plan, work that was cut off, failed or still runs is not checked off', async t => {
    const change = calls(write('form.txt'))
    const open = `○ Understand the request ✓ Make the change ○ Check it works ${GOAL}`
    const untilReleased = 'for i in $(seq 600); do [ -e release ] && break; sleep 0.05; done'
    const asking = await stage(t)
    asking.model.script('#go', [change, calls(bash('exit 1', 'Run the tests')), calls(bash('ls', 'List the pages')), says('The tests fail. Should I fix the old test too?')])
    await asking.session.ask(REQUEST)
    await asking.session.moves(open)
    const running = await stage(t)
    running.model.script('#go', [change, calls(bash(untilReleased, 'Run the tests', { run_in_background: true })), says('The tests are running. Should I also update the docs?')])
    await running.session.ask(REQUEST)
    await running.session.moves(open)
    fs.writeFileSync(running.file('release'), '')
    const cut = await working(t, [change])
    const failed = await stage(t, { side: () => ({ text: LEFT }) })
    failed.model.script('#go', [change, calls(bash('exit 1', 'Run the tests')), says('The tests fail.')])
    await failed.session.ask(REQUEST)
    await failed.session.moves(open)
    const waiting = await stage(t)
    waiting.model.script('#go', [change, calls(bash(untilReleased, 'Run the tests', { run_in_background: true })), says('The tests run.')])
    await waiting.session.ask(REQUEST)
    await waiting.session.moves(open)
    fs.writeFileSync(waiting.file('release'), '')
    await cut.session.interrupt()
    await cut.session.moves(`○ Understand the request ○ Make the change ○ Check it works ${GOAL}`)
  })

  test('a commit is no check, and a deploy is the change', async t => {
    for (const [replies, moves] of [
      [[calls(write('form.txt')), calls(bash('touch sent', 'Commit the change'))], `✓ Make the change ${GOAL}`],
      [[calls(bash('touch sent', 'Deploy the shop'))], `✓ Make the change ${GOAL}`],
    ]) {
      const set = await stage(t, { side: () => ({ text: FINISHED }) })
      set.model.script('#go', [...replies, says('Merged.')])
      await set.session.ask(REQUEST)
      await set.session.moves(moves)
    }
  })

  test('after a stopped plan, going on starts the moves again and a new list leaves the old steps out', async t => {
    const task = subject => calls({ name: 'TaskCreate', input: { subject, description: subject } })
    const move = (taskId, status) => calls({ name: 'TaskUpdate', input: { taskId, status } })
    const plan = [task('Find the bug'), task('Rebuild the form'), move('1', 'completed'), move('2', 'in_progress'), calls(write('form.txt'))]
    const stopped = async () => {
      const set = await working(t, plan, { tasks: 'task' })
      await set.session.drawn(words => words.includes('Rebuilding form'), WORKING)
      await set.session.interrupt()
      return set
    }
    const again = await stopped()
    again.model.script('#more', [calls(bash('ls', 'List the pages')), again.held().reply])
    again.session.say('continue #more')
    await again.reaches(1, '#more')
    await again.session.moves(`${ACTS} ${GOAL}`, WORKING)
    const next = await stopped()
    next.model.script('#okay', [task('Collect the changes'), task('Draft the notes'), move('3', 'in_progress'), next.held().reply])
    next.session.say('Write the release notes for the shop. #okay')
    await next.reaches(3, '#okay')
    await next.session.moves('▶ Collect changes ○ Draft notes ⚑ Write the release notes for the shop', WORKING)
  })

  test('the moves make way for steps that wrap', async t => {
    const long = 'the signup form on phones, tablets and laptops so that every person can join the shop'
    const steps = ['Find', 'Rebuild', 'Test', 'Check', 'Polish', 'Publish'].map((verb, index) => [`${verb} ${long}`, index === 0 ? 'in_progress' : 'pending'])
    const set = await working(t, [calls(todos(...steps))])
    await set.session.drawn((_, tree) => movesIn(tree) !== '', { ...WORKING, columns: 140, rows: 18 })
    assert.equal(movesIn(await set.session.render({ ...WORKING, columns: 80, rows: 16 })), '')
    assert.notEqual(movesIn(await set.session.render({ ...WORKING, columns: 80, rows: 18 })), '')
  })

  test('how to talk to the person never becomes the work or the goal', async t => {
    for (const said of ['Ask me a question before you change anything. #go', 'Update me the moment the tests pass. #go']) {
      const set = await working(t, [], { say: said })
      await set.session.moves(ACTS, WORKING)
      await set.session.reads('⚙️ I am working Working on your request', WORKING)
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
    const later = await working(t, [calls(todos(['Find the bug', 'completed'])), calls(bash('ls', 'List the pages'))])
    await later.session.reads('⚙️ I am working Finishing up ✓ Find the bug', WORKING)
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

  for (const next of ['/fix the signup form. #go', 'Fix the signup form. #go'])
    test(`until the turn of "${next}" starts no row shows the old request`, async t => {
      const slow = { hooks: { UserPromptSubmit: [{ hooks: [{ type: 'command', command: 'sleep 1' }] }] } }
      const set = await stage(t, { files: { '.claude/commands/fix.md': 'Fix this: $ARGUMENTS', '.claude/settings.json': JSON.stringify(slow) } })
      set.model.script('#go', [set.held().reply])
      await set.session.ask('Rebuild the checkout page. #old')
      await set.session.drawn(words => !words.includes('Rebuilding'), WORKING)
      set.session.say(next)
      const rows = new Set()
      await set.session.drawn(words => rows.add(words) && words.includes('Fixing signup form'), WORKING)
      assert.ok(![...rows].some(words => /Rebuild/.test(words)), [...rows].join('\n'))
      assert.ok(rows.has('⚙️ I am working'))
    })

  test('a command that starts no turn shows no old request', { skip: !hasTmux(), timeout: 120_000 }, async t => {
    const defer = cleanups(t)
    const model = await startModel(defer)
    const terminal = await startTerminal({ defer, model, box: sandbox(defer), columns: 100, rows: 40 })
    model.script('#old', [says('The page is rebuilt.')])
    await terminal.type('Rebuild the checkout page. #old')
    await terminal.shows(/The page is rebuilt/)
    await terminal.shows(/I could not tell|Ready for your message|Not done|Fully done/)
    const summary = gate()
    defer(summary.open)
    model.script('summary of', [{ hold: summary.wait, say: 'Rebuilt.' }])
    await terminal.type('/compact')
    await terminal.shows(/Compacting/)
    for (let look = 0; look < 20; look += 1) {
      assert.match(terminal.screen(), /I am working/)
      assert.doesNotMatch(terminal.screen(), /Rebuilding/)
      await sleep(50)
    }
  })

  test('a long line is cut to one row', { skip: !hasTmux(), timeout: 120_000 }, async t => {
    const defer = cleanups(t)
    const model = await startModel(defer)
    const terminal = await startTerminal({ defer, model, box: sandbox(defer), columns: 40, rows: 40 })
    model.script('#go', [calls(todos(['Investigate intermittently disconnecting authentication notifications', 'in_progress'])), calls(bash('sleep 100', 'Build the site'))])
    await terminal.type(REQUEST)
    await terminal.shows(/I am working.*\n *Investigating intermittently.*\n *▶ Investigate/)
  })

  test('a count never reaches the line or the goal', async t => {
    const step = await working(t, [calls(todos(['Fix the 3 failing tests', 'in_progress']))])
    await step.session.reads('⚙️ I am working Fixing failing tests ▶ Fix the 3 failing tests', WORKING)
    const share = await working(t, [calls(todos(['Fix 3 of 7 tests', 'in_progress']))])
    await share.session.reads('⚙️ I am working Fixing signup form on phones ▶ Fix 3 of 7 tests', WORKING)
    for (const [title, line] of [
      ['Check the last 20 commits', 'Checking last commits'],
      ['Fix the 1 failing test', 'Fixing failing test'],
      ['Fix three of the seven bugs', 'Fixing signup form on phones'],
      ['Fix the remaining 7 errors', 'Fixing remaining errors'],
      ['Fix the 2 bugs and 3 typos', 'Fixing bugs and typos'],
      ['Delete 1,200 rows', 'Deleting rows'],
      ['Send notes to 6 people', 'Fixing signup form on phones'],
      ['Fix the two broken links', 'Fixing broken links'],
      ['Fix about twenty tests', 'Fixing tests'],
      ['Check 12 links, 3 broken', 'Checking links'],
      ['Fix 3 remaining tests out of 7', 'Fixing remaining tests'],
      ['Delete 3 million rows', 'Deleting rows'],
      ['Make the 3 failing tests pass', 'Making failing tests pass'],
      ['Fix failing tests - 5 left', 'Fixing failing tests'],
      ['Address 6 review comments', 'Address review comments'],
      ['Fix three of the failing tests', 'Fixing failing tests'],
      ['Fix the 3 eslint errors', 'Fixing signup form on phones'],
      ['Fix all 3 eslint errors', 'Fixing signup form on phones'],
      ['Fix bugs in 2 docker images', 'Fixing bugs'],
      ['Remove all but 2 backups', 'Fixing signup form on phones'],
    ]) {
      const counted = await working(t, [calls(todos([title, 'in_progress']))])
      await counted.session.reads(`⚙️ I am working ${line} ▶ ${title}`, WORKING)
    }
    const asked = await working(t, [], { say: 'Fix the 14 broken links in the docs. #go' })
    await asked.session.reads('⚙️ I am working Fixing broken links in docs', WORKING)
    await asked.session.moves(`${ACTS} ⚑ Fix the broken links in the docs`, WORKING)
  })

  test('in a short window the line goes before the current step does', async t => {
    const set = await working(t, [calls(todos(...PLAN))])
    await set.session.reads(`⚙️ I am working Finding bug ${STEPS}`, WORKING)
    const rowsAt = async rows => (await set.session.render({ ...WORKING, rows })).children.map(textIn).filter(Boolean)
    assert.deepEqual(await rowsAt(2), ['⚙️ I am working', '▶ Find the bug'])
    assert.deepEqual(await rowsAt(3), ['⚙️ I am working', 'Finding bug', '▶ Find the bug'])
    assert.deepEqual(await rowsAt(4), ['⚙️ I am working', 'Finding bug', '▶ Find the bug', '+3 more'])
  })

  test('a chat message is never the goal or the line', async t => {
    const set = await working(t, [], { say: 'thanks, the checks look good to me #hi', marker: '#hi' })
    await set.session.reads('⚙️ I am working Working on your request', WORKING)
    await set.session.moves(ACTS, WORKING)
  })

  for (const said of ['thanks', 'yes', 'why?', 'continue'])
    test(`"${said}" after a request does not bring the old request back`, async t => {
      const set = await stage(t)
      set.model.script('#okay', [set.held().reply])
      await set.session.ask('Rebuild the checkout page for phones. #old')
      set.session.say(`${said} #okay`)
      await set.reaches(0, '#okay')
      await set.session.reads('⚙️ I am working Working on your request', WORKING)
    })

  test('a number that names something stays in the line', async t => {
    for (const [title, line] of [
      ['Review PR 412 comments', 'Reviewing PR 412 comments'],
      ['Fix error 404 pages', 'Fixing error 404 pages'],
      ['Fix port 8080 conflicts', 'Fixing port 8080 conflicts'],
      ['Send invoice 1042 to the shop', 'Sending invoice 1042 to shop'],
      ['Set retries to 3 times', 'Setting retries to 3 times'],
    ]) {
      const named = await working(t, [calls(todos([title, 'in_progress']))])
      await named.session.reads(`⚙️ I am working ${line} ▶ ${title}`, WORKING)
    }
  })

  test('after a side task ends the line goes back to the step in hand', async t => {
    const task = subject => calls({ name: 'TaskCreate', input: { subject, description: subject } })
    const move = (taskId, status) => calls({ name: 'TaskUpdate', input: { taskId, status } })
    const set = await working(t, [task('Find the bug'), task('Write the copy'), move('1', 'in_progress'), move('2', 'in_progress'), move('2', 'completed')], { tasks: 'task' })
    await set.session.reads('⚙️ I am working Finding bug ▶ Find the bug ✓ Write the copy', WORKING)
  })

  test('the line never says the opposite of the step', async t => {
    for (const [title, line] of [
      ['Delete all users in the database except admins', 'Deleting all users in database except admins'],
      ['Remove old accounts from the shop but keep the admins', 'Removing old accounts from shop but keep admins'],
      ['Delete customers with 0 orders', 'Fixing signup form on phones'],
      ['Delete customers with fewer than 2 orders', 'Fixing signup form on phones'],
      ['Delete all files in dist/', 'Fixing signup form on phones'],
      ['Drop all tables in the shop_test database', 'Fixing signup form on phones'],
      ['Publish the drafts and skip unfinished ones', 'Fixing signup form on phones'],
      ['Disable the tests in form.test.ts', 'Fixing signup form on phones'],
      ['Fix the login button in form.ts', 'Fixing login button'],
      ["Make sure users can't log in without a password", "Making sure users can't log in without password"],
      ['Delete button in the header', 'Delete button in header'],
      ['Test create and delete', 'Testing create and delete'],
      ['Stop the server from deleting old uploads by mistake', 'Stopping server from deleting old uploads by mistake'],
      ['Keep duplicate rows from being added to the sheet', 'Keeping duplicate rows from being added to sheet'],
      ['Hide products with 3 reviews or fewer on the home page', 'Fixing signup form on phones'],
      ["Make sure guests can't check out", "Making sure guests can't check out"],
      ['Migrate from Python 3.11 to 3.12', 'Migrating from Python 3.11 to 3.12'],
      ['Upgrade Node from 18 to 20', 'Upgrading Node from 18 to 20'],
      ['Change the price from 20 to 25 dollars', 'Changing price from 20 to 25 dollars'],
    ]) {
      const step = await working(t, [calls(todos([title, 'in_progress']))])
      await step.session.reads(`⚙️ I am working ${line} ▶ ${title}`, WORKING)
    }
    for (const [say, line] of [
      ['Delete all my photos from 2019 except the wedding.', 'Deleting all photos from 2019 except wedding'],
      ['Delete the customers with 0 orders.', 'Working on your request'],
      ['Delete all files in dist/.', 'Working on your request'],
      ['Delete all the old photos - except the wedding ones.', 'Working on your request'],
      ['Write the email; do not send it.', 'Working on your request'],
      ['Send the newsletter: only to testers.', 'Working on your request'],
      ['Delete all photos and keep wedding ones.', 'Working on your request'],
      ['Deploy the site if api.test.ts passes.', 'Working on your request'],
      ['Set the password for admin to hunter22x', 'Working on your request'],
      ['Now deploy the shop for me.', 'Deploying shop for me'],
      ["Please make sure the form can't be submitted without an email.", 'Working on your request'],
    ]) {
      const asked = await working(t, [], { say: `${say} #go` })
      await asked.session.reads(`⚙️ I am working ${line}`, WORKING)
    }
  })

  test('a request that is not one clear order shows no line of its own', async t => {
    const files = { '.claude/commands/estimate.md': 'Estimate only: $ARGUMENTS' }
    for (const [say, line] of [
      ['/estimate delete the old accounts', 'Working on your request'],
      ['Proofread this email:\nHi team,\nPlease remove the old banner from the site.\nThanks', 'Working on your request'],
      ['Review this plan:\n1. Delete the old accounts table\n2. Create the new table', 'Working on your request'],
      ['My boss wrote this. Please delete the old accounts by Friday. How should I reply?', 'Working on your request'],
      ['Delete all my old photos. Keep the wedding ones.', 'Working on your request'],
      ['Delete the old branches. Actually, wait, just list them.', 'Working on your request'],
      ['Remove the users with 2 accounts.', 'Working on your request'],
      ['Reduce checkout from 5 steps to 3 steps.', 'Working on your request'],
      ['Create a user jane with password bluebird', 'Working on your request'],
      ['Change the password for Jane to bluebird today', 'Working on your request'],
      ['Add a password reset link to the login page.', 'Adding password reset link to login page'],
      ['Is this rude?\n\nPlease fix the header by Friday.', 'Working on your request'],
      ["Update the packages. Only tell me what's outdated.", 'Working on your request'],
      ['Remove users who ordered 2 items.', 'Working on your request'],
      ['Reset the password for jane and make it bluebird', 'Working on your request'],
      ['Change the door code to 4821', 'Working on your request'],
      ['Set Summer2024 as the admin password', 'Working on your request'],
      ['Change the wifi pass to bluebird', 'Working on your request'],
      ['Would you delete the old table?', 'Working on your request'],
      ['Can you merge a PR without approval?', 'Working on your request'],
      ['I want to open a bakery', 'Working on your request'],
      ['Delete button removes the wrong row', 'Working on your request'],
      ['Open the app then it crashes', 'Working on your request'],
      ['Add edit and delete', 'Working on your request'],
      ['Set the passkey to bluebird', 'Working on your request'],
      ['Can you search the web?', 'Working on your request'],
      ['Delete a user and their posts stay', 'Working on your request'],
      ['Update the live prices - ask me first', 'Working on your request'],
      ['Can you fix the header on phones?', 'Fixing header on phones'],
      ['Hi there! Please fix the signup form on phones. Thanks!', 'Fixing signup form on phones'],
    ]) {
      const asked = await working(t, [], { files, say: `${say} #go` })
      await asked.session.reads(`⚙️ I am working ${line}`, WORKING)
    }
  })

  test('a message sent while Claude works takes the old request off the line', { skip: !hasTmux(), timeout: 120_000 }, async t => {
    const defer = cleanups(t)
    const model = await startModel(defer)
    const terminal = await startTerminal({ defer, model, box: sandbox(defer), columns: 100, rows: 40 })
    const last = gate()
    defer(last.open)
    model.script('#go', [calls(bash('sleep 8', 'Wait a bit')), { hold: last.wait, say: 'ok' }])
    await terminal.type('Rebuild the checkout page for phones. #go')
    await terminal.shows(/Rebuilding checkout page/)
    await terminal.type('just list them')
    await terminal.shows(/Working on your request/)
  })

  test('a reply after a finished plan does not say it is finishing up', async t => {
    const set = await stage(t)
    set.model.script('#go', [calls(todos(['Fix the bug', 'completed'])), says('The bug is fixed. Shall I also rebuild the checkout page?')])
    set.model.script('#yes', [calls(bash('ls', 'List the pages')), set.held().reply])
    await set.session.ask(REQUEST)
    set.session.say('yes #yes')
    await set.reaches(3, '#yes')
    await set.session.reads('⚙️ I am working Working on your request ✓ Fix the bug', WORKING)
  })

  test('a slash command names the new work while an old step is still open', async t => {
    const set = await stage(t, { files: { '.claude/commands/fix.md': 'Fix this: $ARGUMENTS' } })
    set.model.script('#old', [calls(todos(['Rebuild the checkout page', 'in_progress'])), says('I got half way.')])
    set.model.script('#go', [set.held().reply])
    await set.session.ask('Rebuild the shop. #old')
    set.session.say('/fix the signup form. #go')
    await set.session.reads('⚙️ I am working Fixing signup form ▶ Rebuild the checkout page', WORKING)
  })

  test('listing the tasks, or finishing the new one, does not bring the old request back', async t => {
    const task = subject => calls({ name: 'TaskCreate', input: { subject, description: subject } })
    const move = (taskId, status) => calls({ name: 'TaskUpdate', input: { taskId, status } })
    for (const [replies, rows] of [
      [[calls({ name: 'TaskList', input: {} })], '▶ Rebuild the checkout page'],
      [[task('Fix the signup form'), move('2', 'in_progress'), move('2', 'completed')], '▶ Rebuild the checkout page ✓ Fix the signup form'],
      [[move('1', 'completed'), calls(bash('ls', 'List the pages')), calls({ name: 'TaskList', input: {} })], '✓ Rebuild the checkout page'],
      [[move('1', 'pending'), move('1', 'in_progress'), move('1', 'completed'), calls(bash('ls', 'List the pages'))], '✓ Rebuild the checkout page'],
    ]) {
      const set = await stage(t, { tasks: 'task', allow: 'TaskCreate,TaskUpdate,TaskList' })
      set.model.script('#old', [task('Rebuild the checkout page'), move('1', 'in_progress'), says('I got half way.')])
      set.model.script('#go', [...replies, set.held().reply])
      await set.session.ask('Rebuild the shop. #old')
      set.session.say(REQUEST)
      await set.reaches(3 + replies.length)
      await set.session.reads(`⚙️ I am working Fixing signup form on phones ${rows}`, WORKING)
    }
  })

  test('a new request of three words or fewer is named while an old step is still open', async t => {
    for (const [say, line] of [['Fix the header', 'Fixing header'], ['Rename the shop', 'Renaming shop'], ['commit and push', 'Working on your request'], ['Fix header', 'Working on your request'], ['continue', 'Rebuilding checkout page']]) {
      const set = await stage(t)
      set.model.script('#old', [calls(todos(['Rebuild the checkout page', 'in_progress'])), says('I got half way.')])
      set.model.script(say, [calls(bash('ls', 'List the pages')), set.held().reply])
      await set.session.ask('Rebuild the shop. #old')
      set.session.say(say)
      await set.reaches(3, say)
      await set.session.reads(`⚙️ I am working ${line} ▶ Rebuild the checkout page`, WORKING)
    }
  })

  test('a turn that background news starts does not bring the old request back', async t => {
    const set = await stage(t)
    set.model.script('#old', [calls(bash('sleep 2', 'Run the build', { run_in_background: true })), says('Started.'), set.held().reply])
    await set.session.ask('Rebuild the checkout page for phones. #old')
    await set.reaches(2, '#old')
    await set.session.reads('⚙️ I am working Working on your request', WORKING)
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

  test('a step you refuse is off the line until the plan moves', async t => {
    const plan = calls(todos(['Delete the old accounts', 'in_progress']))
    const question = 'Delete the old accounts?'
    const chosen = await stage(t)
    chosen.model.script('#go', [plan, calls(ask(question)), chosen.held().reply])
    chosen.session.say(REQUEST)
    await until('the question', () => chosen.session.permissions[0])
    const asked = chosen.session.permissions[0]
    chosen.session.respond(asked, { behavior: 'allow', updatedInput: { ...asked.request.input, answers: { [question]: 'Red' } } })
    await chosen.session.reads('⚙️ I am working Fixing signup form on phones ▶ Delete the old accounts', WORKING)
    const denied = await stage(t, { allow: 'TodoWrite' })
    denied.model.script('#go', [plan, calls(bash('rm -r old', 'Delete them')), denied.held().reply])
    denied.session.say(REQUEST)
    await until('the permission', () => denied.session.permissions[0])
    denied.session.respond(denied.session.permissions[0], { behavior: 'deny', message: 'no' })
    await denied.session.reads('⚙️ I am working Fixing signup form on phones ▶ Delete the old accounts', WORKING)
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

  test('a new request closes the move that was open', async t => {
    const set = await working(t, [calls(todos(...PLAN))])
    await opened(set, 0)
    await set.session.interrupt()
    set.model.script('#okay', [set.held().reply])
    set.session.say('Rebuild the checkout page. #okay')
    const tree = await set.session.drawn(words => words.includes('⚑ Rebuild the checkout page'), WORKING)
    assert.ok(!textIn(tree).includes('Close'), textIn(tree))
  })

  for (const surface of SURFACES)
    test(`every move opens and closes at every width and the row keeps its words on ${surface}`, async t => {
      const set = await working(t, [calls(todos(...PLAN))], { surface })
      await set.session.drawn(words => words.includes('Finding bug'), WORKING)
      for (const columns of WIDTHS) {
        const options = { ...WORKING, columns }
        const closed = textIn(await set.session.render(options))
        for (const [index, step] of ['▶ Find the bug', '○ Rebuild the form ○ Test on phones', '○ Tell the team'].entries()) {
          const open = await set.session.pressKey('move:', index, options)
          assert.equal(unmarked(textIn(open)), `${closed} ${step} ✕ Close`, `${columns} columns, move ${index}`)
          const shut = index === 1 ? set.session.pressKey('close', 0, options) : set.session.pressKey('move:', index, options)
          assert.equal(textIn(await shut), closed, `${columns} columns, move ${index} closed`)
        }
      }
    })

  test('a long plan opens around the current step and Earlier and Later bring back the rest', async t => {
    const names = [...'abcdefghijklmnopqrstuvwxyzABCD']
    const steps = names.map((name, index) => [`Check page ${name}`, index < 5 ? 'completed' : index === 5 ? 'in_progress' : 'pending'])
    const set = await working(t, [calls(todos(...steps))])
    const window = '✓ Check page c ✓ Check page d ✓ Check page e ▶ Check page f ○ Check page g ○ Check page h'
    const whole = names.slice(0, 10).map((name, index) => `${index < 5 ? '✓' : index === 5 ? '▶' : '○'} Check page ${name}`).join(' ')
    for (const more of ['earlier:', 'later:']) {
      assert.ok(restIn(await opened(set, 0)).endsWith(`Earlier ${window} Later ✕ Close`))
      assert.ok(restIn(await set.session.pressKey(more, 0, TALL)).endsWith(`${whole} ✕ Close`))
      await set.session.pressKey('close', 0, TALL)
    }
  })

  test('before any step exists an opened move says Nothing yet', async t => {
    const set = await working(t, [])
    assert.ok(restIn(await opened(set, 1)).endsWith('Nothing yet ✕ Close'))
  })

  test('control characters never reach an opened move', async t => {
    const set = await working(t, [calls(todos(['Build\u0007 the \u001b[31mform', 'in_progress']))])
    const tree = await opened(set, 0)
    assert.ok(restIn(tree).endsWith('▶ Build the form ✕ Close'), restIn(tree))
  })

  test('looks, changes, runs and helpers each give one dot that shows its words when pressed', async t => {
    const set = await stage(t, { files: { 'form.ts': 'a\n' }, side: () => ({ text: FINISHED }) })
    await kindled(set, t)
    let tree = await set.session.drawn(words => words.includes('▶ Find bug'), WORKING)
    tree = await set.session.pressKey('move:', 0, WORKING)
    assert.deepEqual(dotsIn(tree).map(dot => dot.props.label), ['⌕', '✕', '✎', '⑂'])
    const closed = textIn(tree)
    for (const [index, words] of ['✓ Reading', '✕ Run the tests failed', '✓ Making changes', '✓ Helper: Trace it'].entries()) {
      tree = await pressed(set, tree, index)
      assert.ok(textIn(tree).includes(words), textIn(tree))
      assert.deepEqual(fadedIn(tree), [0, 1, 2, 3].map(each => each !== index))
      assert.equal(textIn(tree).replace(` ${words}`, ''), closed)
    }
    tree = await pressed(set, tree, 3)
    assert.equal(textIn(tree), closed)
    assert.deepEqual(fadedIn(tree), [false, false, false, false])
  })

  test('a refused tool shows as a failed dot', async t => {
    const set = await stage(t, { allow: 'Read' })
    set.model.script('#go', [calls(bash('touch kept.txt', 'Save the page')), set.held().reply])
    set.session.say(REQUEST)
    await set.session.drawn(() => set.session.permissions.length > 0, WORKING)
    set.session.respond(set.session.permissions[0], { behavior: 'deny', message: 'no' })
    await set.reaches(1)
    const tree = await set.session.pressKey('move:', 1, WORKING)
    assert.deepEqual(dotsIn(tree).map(dot => dot.props.label), ['✕'])
    assert.ok(textIn(await pressed(set, tree, 0)).includes('✕ Save the page failed'))
  })

  test('a call reported twice is one dot', async t => {
    const set = await stage(t)
    const twice = { ...bash('ls', 'List the pages'), id: 'toolu_twice' }
    set.model.script('#go', [calls(twice), calls(twice), set.held().reply])
    set.session.say(REQUEST)
    await set.reaches(2)
    const tree = await set.session.pressKey('move:', 0, WORKING)
    assert.equal(dotsIn(tree).length, 1, textIn(tree))
  })

  for (const surface of SURFACES)
    test(`a long run stacks, opens and folds, and Earlier brings back an early failure on ${surface}`, async t => {
      const many = Array.from({ length: 30 }, (_, index) => bash(`ls ${index} || true`, `Look at page ${index}`))
      const set = await working(t, [calls(todos(...PLAN)), calls(bash('false', 'Run the tests')), calls(...many)], { surface })
      await set.session.drawn(words => words.includes('▶ Find bug'), WORKING)
      for (const columns of [100, 30]) {
        const options = { ...TALL, columns }
        const press = stepping(set, options)
        const shut = await set.session.pressKey('move:', 0, options)
        assert.equal(dotsIn(shut).length, 0)
        assert.deepEqual(buttonsIn(shut, 'run:').map(tile => tile.props.label), ['⌕…'])
        const older = await press(shut, 'earlier:')
        assert.deepEqual(dotsIn(older).map(dot => dot.props.label), ['✕'])
        assert.equal(buttonsIn(older, 'earlier:').length, 0)
        assert.ok(textIn(await press(older, 'dot:')).includes('✕ Run the tests failed'))
        await press(await set.session.render(options), 'dot:')
        const unfolded = await press(await set.session.render(options), 'run:')
        assert.equal(dotsIn(unfolded).length, 31)
        const folded = await press(unfolded, 'fold:')
        assert.deepEqual([dotsIn(folded).length, buttonsIn(folded, 'run:').length], [1, 1])
        await set.session.pressKey('close', 0, options)
      }
    })

  for (const surface of SURFACES)
    test(`a step title opens its detail and a part its actions, and no press removes a word on ${surface}`, async t => {
      const reads = set => calls(read(set.file('one.ts')), read(set.file('two.ts')))
      const learned = { say: 'The form breaks when the name is empty.', tools: [bash('false', 'Run the tests')] }
      const set = await working(t, [calls(todos(...PLAN)), reads, learned], { surface, files: { 'one.ts': 'a\n', 'two.ts': 'a\n' } })
      await set.session.drawn(words => words.includes('▶ Find bug'), WORKING)
      for (const columns of [100, 30]) {
        const options = { ...TALL, columns }
        const press = stepping(set, options)
        const shut = await set.session.pressKey('move:', 0, options)
        const detail = await press(shut, 'step:')
        keeps(shut, detail)
        assert.ok(textIn(detail).includes('▶ Find the bug ▾'), textIn(detail))
        assert.ok(textIn(detail).includes('Find the bug Learned: The form breaks when the name is empty. ✓ Read'), textIn(detail))
        assert.ok(textIn(detail).includes('✕ Run the tests failed'), textIn(detail))
        const part = await press(detail, 'part:')
        keeps(detail, part)
        assert.deepEqual(buttonsIn(part, 'action:').map(action => action.props.label), ['Reading', 'Reading'])
        const lit = await press(part, 'action:', 1)
        keeps(part, lit)
        assert.ok(textIn(lit).includes('✓ Reading Find the bug'), textIn(lit))
        const unlit = await press(lit, 'action:', 1)
        assert.equal(textIn(unlit), textIn(part))
        const closed = await press(unlit, 'part:')
        assert.equal(textIn(closed), textIn(detail))
        assert.equal(textIn(await press(closed, 'step:')), textIn(shut))
        await set.session.pressKey('close', 0, options)
      }
    })

  for (const surface of SURFACES)
    test(`a press on a dot shows its words and keeps the row on ${surface}`, async t => {
      const set = await working(t, [calls(todos(...PLAN)), calls(bash('false', 'Run the tests'))], { surface })
      await set.session.drawn(words => words.includes('▶ Find bug'), WORKING)
      for (const columns of WIDTHS) {
        const options = { ...WORKING, columns }
        const tree = await set.session.pressKey('move:', 0, options)
        const lit = textIn(await set.session.pressKey('dot:', 0, options))
        assert.ok(lit.includes('✕ Run the tests failed'), `${columns} columns: ${lit}`)
        assert.equal(lit.replace(' ✕ Run the tests failed', ''), textIn(tree))
        assert.equal(textIn(await set.session.pressKey('dot:', 0, options)), textIn(tree))
        await set.session.pressKey('close', 0, options)
      }
    })

  test('in the terminal a person can press a dot', { skip: !hasTmux(), timeout: 120_000 }, async t => {
    const defer = cleanups(t)
    const model = await startModel(defer)
    const terminal = await startTerminal({ defer, model, box: sandbox(defer), columns: 100, rows: 40 })
    model.script('#go', [calls(todos(...PLAN)), calls(bash('false', 'Run the tests')), calls(bash('sleep 200', 'Build the site'))])
    await terminal.type(REQUEST)
    await terminal.shows(/▶ Find bug/)
    await terminal.click('Find bug')
    await terminal.shows(/▶ Find the bug +✕ +▷/)
    await terminal.click('✕ ▷')
    await terminal.shows(/✕ Run the tests failed/)
    await terminal.click('✕ ▷')
    await terminal.gone(/Run the tests failed/)
  })

  test('an opened move never pushes a list row or the current step out of a short window', async t => {
    const set = await working(t, [calls(todos(...PLAN))])
    await set.session.moves(`▶ Find bug ○ Rebuild form ○ Tell team ${GOAL}`, WORKING)
    await opened(set, 1)
    const one = '○ Rebuild the form ✕ Close'
    const both = '○ Rebuild the form ○ Test on phones ✕ Close'
    for (const [columns, fits] of [[140, 8], [80, 9], [46, 10]])
      for (let rows = 6; rows <= 14; rows += 1) {
        const tree = await set.session.render({ ...WORKING, columns, rows })
        const spare = rows - fits
        const steps = spare <= 0 ? '' : spare < 3 ? one : both
        assert.equal(restIn(tree), `⚙️ I am working Finding bug ${STEPS} ${steps}`.trim(), `${columns} columns, ${rows} rows`)
      }
  })

  test('an opened move with dots and a pressed dot keeps every list row in a short window', async t => {
    const set = await working(t, [calls(todos(...PLAN)), calls(bash('false', 'Run the tests'), bash('touch kept.txt', 'Save the page'))])
    await set.session.moves(`▶ Find bug ○ Rebuild form ○ Tell team ${GOAL}`, WORKING)
    await opened(set, 0)
    await set.session.pressKey('dot:', 0, TALL)
    const bare = '▶ Find the bug ✕ Close'
    const lit = '▶ Find the bug ✕ ▷ ✕ Run the tests failed ✕ Close'
    for (const [columns, fits] of [[140, 8], [80, 9], [46, 10]])
      for (let rows = 6; rows <= 14; rows += 1) {
        const tree = await set.session.render({ ...WORKING, columns, rows })
        const spare = rows - fits
        const steps = spare <= 0 ? '' : spare < 4 ? bare : lit
        assert.equal(restIn(tree), `⚙️ I am working Finding bug ${STEPS} ${steps}`.trim(), `${columns} columns, ${rows} rows`)
      }
  })

  test('a file name, a command, a count or a key never reaches the words of a dot, a part or a step', async t => {
    const set = await stage(t, { files: { 'one.ts': 'a\n' } })
    set.model.script('#go', [calls(todos(...PLAN)), calls(read(set.file('one.ts')), bash('ls pages', 'Run npm test'), bash('ls forms', 'Count 12 files'), write('notes.txt'), bash('ls keys', 'Log in with password=Zq7canary')), { say: 'The bug is in form.ts.', tools: [bash('false', 'Run the tests')] }, set.held().reply])
    set.session.say(`${REQUEST} #go`)
    await set.reaches(3)
    await set.session.drawn((_, tree) => movesIn(tree).includes('▶'), WORKING)
    let tree = await opened(set, 0)
    const technical = /one\.ts|notes\.txt|form\.ts|npm|12 files|Zq7canary/
    const seen = [textIn(tree)]
    for (let index = 0; index < dotsIn(tree).length; index += 1) {
      await set.session.pressKey('dot:', index, TALL)
      seen.push(textIn(await set.session.render(TALL)))
    }
    await set.session.pressKey('step:', 0, TALL)
    tree = await set.session.render(TALL)
    seen.push(textIn(tree))
    for (let index = 0; index < buttonsIn(tree, 'part:').length; index += 1) {
      await set.session.pressKey('part:', index, TALL)
      seen.push(textIn(await set.session.render(TALL)))
    }
    for (const words of seen) assert.doesNotMatch(words, technical)
    for (const words of [/Reading/, /Making changes/, /Run the tests/]) assert.match(seen.join(' '), words)
    assert.doesNotMatch(textIn(tree), /Learned:/)
  })

  test('an opened step and an opened stack keep every list row in a short window', async t => {
    const many = Array.from({ length: 30 }, (_, index) => bash(`touch page${index}`, `Save page ${index}`))
    const set = await working(t, [calls(todos(...PLAN)), { say: 'The form breaks when the name is empty.', tools: [bash('false', 'Run the tests')] }, calls(...many)])
    await set.session.moves(`▶ Find bug ○ Rebuild form ○ Tell team ${GOAL}`, WORKING)
    await opened(set, 0)
    const shown = async () => {
      const seen = []
      for (const [columns, fits] of [[140, 8], [80, 9], [46, 10]])
        for (let rows = 6; rows <= 24; rows += 1) {
          const tree = await set.session.render({ ...WORKING, columns, rows })
          const text = `${columns} columns, ${rows} rows: ${textIn(tree)}`
          assert.ok(restIn(tree).startsWith(`⚙️ I am working Finding bug ${STEPS}`), text)
          if (rows <= fits) assert.equal(restIn(tree), `⚙️ I am working Finding bug ${STEPS}`, text)
          seen.push({ columns, spare: rows - fits, rows: restIn(tree).split(`${STEPS} `)[1] ?? '', fold: buttonsIn(tree, 'fold:').length })
        }
      return seen
    }
    await set.session.pressKey('step:', 0, TALL)
    const detailed = await shown()
    for (const { spare, rows } of detailed) {
      if (spare <= 2) assert.doesNotMatch(rows, /Learned:/)
      if (spare >= 14) assert.match(rows, /Find the bug Learned: The form breaks when the name is empty\./)
    }
    await set.session.pressKey('run:', 0, TALL)
    const stacked = await shown()
    for (const { spare, rows } of stacked) if (spare <= 1) assert.doesNotMatch(rows, /Fold/)
    assert.ok(stacked.some(each => each.rows.includes('Fold')))
  })

  test('a short window keeps one row of the newest dots and drops dots before the step', async t => {
    const set = await working(t, [calls(todos(...PLAN)), calls(...Array.from({ length: 30 }, (_, index) => (index % 2 ? write(`page${index}.txt`) : bash(`touch page${index}`, `Save page ${index}`))))])
    await set.session.moves(`▶ Find bug ○ Rebuild form ○ Tell team ${GOAL}`, WORKING)
    await opened(set, 0)
    for (const [rows, dots] of [[60, 24], [14, 4], [13, 0]]) {
      const tree = await set.session.render({ ...WORKING, columns: 46, rows })
      assert.equal(dotsIn(tree).length, dots, `${rows} rows: ${textIn(tree)}`)
      assert.ok(restIn(tree).includes(`${STEPS} ▶ Find the bug`), `${rows} rows: ${textIn(tree)}`)
    }
  })

  test('in the terminal a person can open and close every move at every width', { skip: !hasTmux(), timeout: 240_000 }, async t => {
    const defer = cleanups(t)
    const model = await startModel(defer)
    const terminal = await startTerminal({ defer, model, box: sandbox(defer), columns: 100, rows: 40 })
    model.script('#go', [calls(todos(...PLAN)), calls(bash('sleep 200', 'Build the site'))])
    await terminal.type(REQUEST)
    const kept = [/I am working/, /Finding bug/, /▶ Find bug/, /○ Rebuild form/, /○ Tell team/, /⚑ Fix the signup form/]
    const stays = what => kept.forEach(words => assert.match(terminal.screen(), words, what))
    for (const columns of WIDTHS) {
      terminal.resize(columns)
      await terminal.shows(new RegExp(`^─{${columns}}$`, 'm'))
      await terminal.shows(columns >= 100 ? /▶ Find bug +○ Rebuild form/ : /▶ Find bug *$/m)
      for (const [move, step] of [['Find bug', /▶ Find the bug/], ['Rebuild form', /○ Rebuild the form/], ['Tell team', /○ Tell the team/]]) {
        await terminal.click(move)
        await terminal.shows(new RegExp(`${step.source}[\\s\\S]*${step.source}`))
        await terminal.shows(/✕ Close/)
        stays(`${columns} columns, ${move} open`)
        await terminal.click(move === 'Tell team' ? '✕ Close' : move)
        await terminal.gone(/✕ Close/)
        stays(`${columns} columns, ${move} closed`)
      }
    }
  })
})
