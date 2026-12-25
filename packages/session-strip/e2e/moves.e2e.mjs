import assert from 'node:assert/strict'
import { describe, test } from 'node:test'

import { gate, startModel } from './model.mjs'
import { cleanups, sandbox, sleep, textIn, until } from './session.mjs'
import { ask, bash, calls, says, stage, todos } from './stage.mjs'
import { hasTmux, startTerminal } from './terminal.mjs'

const WORKING = { isWorking: true }
const REQUEST = 'Fix the signup form on phones. #go'
const PLAN = [['Find the bug', 'in_progress'], ['Rebuild the form', 'pending'], ['Test on phones', 'pending'], ['Tell the team', 'pending']]
const STEPS = '▶ Find the bug ○ Rebuild the form ○ Test on phones ○ Tell the team'

async function working(t, replies, { say = REQUEST, marker = '#go', ...options } = {}) {
  const set = await stage(t, options)
  set.model.script(marker, [...replies, set.held().reply])
  set.session.say(say)
  await set.reaches(replies.length, marker)
  return set
}

describe('live now line', { concurrency: 8 }, () => {
  for (const surface of ['desktop', 'vscode', 'mobile'])
    test(`the line under working says what the current step is on ${surface}`, async t => {
      const set = await working(t, [calls(todos(...PLAN))], { surface })
      await set.session.reads(`⚙️ I am working Finding bug ${STEPS}`, WORKING)
      assert.equal(await set.session.row({ ...WORKING, columns: 30 }), `⚙️ I am working Finding bug ${STEPS}`)
    })

  test('with no plan and no answer from the small model the line comes from the request', async t => {
    const set = await working(t, [], { side: () => ({ status: 500 }) })
    await set.session.reads('⚙️ I am working Fixing signup form on phones', WORKING)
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
      assert.deepEqual([...rows], ['⚙️ I am working', '⚙️ I am working Fixing signup form'])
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

  test('a count never reaches the line', async t => {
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
  })

  test('in a short window the line goes before the current step does', async t => {
    const set = await working(t, [calls(todos(...PLAN))])
    await set.session.reads(`⚙️ I am working Finding bug ${STEPS}`, WORKING)
    const rowsAt = async rows => (await set.session.render({ ...WORKING, rows })).children.map(textIn).filter(Boolean)
    assert.deepEqual(await rowsAt(2), ['⚙️ I am working', '▶ Find the bug'])
    assert.deepEqual(await rowsAt(3), ['⚙️ I am working', 'Finding bug', '▶ Find the bug'])
    assert.deepEqual(await rowsAt(4), ['⚙️ I am working', 'Finding bug', '▶ Find the bug', '+3 more'])
  })

  test('a chat message is never the line', async t => {
    const set = await working(t, [], { say: 'thanks, the checks look good to me #hi', marker: '#hi' })
    await set.session.reads('⚙️ I am working Working on your request', WORKING)
  })

  for (const said of ['thanks', 'yes', 'why?', 'continue'])
    test(`"${said}" after a request does not bring the old request back`, async t => {
      const set = await stage(t)
      set.model.script('#next', [set.held().reply])
      await set.session.ask('Rebuild the checkout page for phones. #old')
      set.session.say(`${said} #next`)
      await set.reaches(0, '#next')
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

  test('clearing the chat takes the line away', async t => {
    const set = await working(t, [calls(todos(...PLAN))])
    await set.session.drawn(words => words.includes('Finding bug'), WORKING)
    await set.session.interrupt()
    set.session.say('/clear')
    await set.session.reads('⚙️ I am working', WORKING)
  })

  test('control characters, a command and a file name never reach the line', async t => {
    const set = await working(t, [calls(todos(['Build\u0007 the \u001b[31mform', 'in_progress']))])
    await set.session.drawn(words => words.startsWith('⚙️ I am working Building form ▶'), WORKING)
    const other = await working(t, [calls(todos(['Edit src/form.ts', 'in_progress']))])
    await other.session.drawn(words => words.startsWith('⚙️ I am working Fixing signup form on phones ▶'), WORKING)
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
  })

  test('nothing is drawn under a survey while the line is there', async t => {
    const set = await working(t, [calls(todos(...PLAN))])
    await set.session.drawn(words => words.includes('Finding bug'), WORKING)
    assert.equal(await set.session.row({ ...WORKING, props: { hasSurvey: true } }), '')
  })

  test('in the terminal the line stays readable, wide and narrow', { skip: !hasTmux(), timeout: 120_000 }, async t => {
    const defer = cleanups(t)
    const model = await startModel(defer)
    const terminal = await startTerminal({ defer, model, box: sandbox(defer), columns: 100, rows: 40 })
    model.script('#go', [calls(todos(...PLAN)), calls(bash('sleep 100', 'Build the site'))])
    await terminal.type(REQUEST)
    for (const columns of [100, 30]) {
      terminal.resize(columns)
      await terminal.shows(/I am working.*\n *Finding bug *\n *▶ Find the bug/)
    }
  })
})
