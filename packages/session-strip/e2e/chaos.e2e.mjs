import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { describe, test } from 'node:test'

import { FINISHED, HEADLINES, LEFT } from '../hooks/strip.ts'
import { restIn, until } from './session.mjs'
import { CURRENT, agent, ask, bash, calls, read, reload, says, stage, todos, watched } from './stage.mjs'

const REQUEST = 'rebuild checkout for phone shoppers #go'
const WORKING = { isWorking: true }
const LONGEST_DRAWN = 102
const BROKEN_CHARACTER = /[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/
const judged = label => () => ({ text: label })

const linesIn = (node, skipMoves = false) => {
  if (typeof node === 'string') return node ? [node] : []
  if (Array.isArray(node)) return node.flatMap(child => linesIn(child, skipMoves))
  if (skipMoves && node?.props?.key === 'moves') return []
  return linesIn(node?.children ?? [], skipMoves)
}

describe('live desktop: things going wrong', { concurrency: 4 }, () => {
  test('a turn interrupted during a running command reads stopped and keeps its step', async t => {
    const set = await stage(t)
    set.model.script('#go', [calls(todos(['Rebuild the page', 'in_progress'])), calls(bash('touch started; sleep 30', 'Wait a long time'))])
    set.session.say(REQUEST)
    await until('the command to start', () => fs.existsSync(set.file('started')))
    await set.session.reads(`${HEADLINES.working} Rebuilding page`, WORKING)
    await set.session.moves('▶ Rebuild page', WORKING)
    await set.session.interrupt()
    await set.session.reads(`${HEADLINES.stopped} Continue`)
    await set.session.moves('○ Rebuild page')
  })

  test('a broken plan, an unknown task and a missing file leave the strip drawing', async t => {
    const set = await stage(t, { side: judged(FINISHED), tasks: 'task', planTool: true, allow: 'Read,TaskUpdate,mcp__ccd_turn__update_plan' })
    const plan = input => ({ name: 'mcp__ccd_turn__update_plan', input })
    const broken = [
      plan({ items: 'everything' }),
      plan({ advance: 'yes', done: [-1, 99, 'two'], start: 1e9 }),
      { name: 'TaskUpdate', input: { taskId: '404', status: 'completed' } },
      read('no-such-file.ts'),
    ]
    const afterBroken = set.held()
    const afterEmpty = set.held()
    set.model.script('#go', [calls(plan({ items: [{ content: 'Rebuild the page', status: 'in_progress' }] })), ...broken.map(each => calls(each)), { ...afterBroken.reply, ...calls(plan({ items: [null, {}, { content: 7 }, { content: 'Ship it' }] })) }, afterEmpty.reply])
    set.session.say(REQUEST)
    await set.reaches(broken.length + 1)
    await set.session.reads(HEADLINES.working, WORKING)
    await set.session.moves('▶ Rebuild page', WORKING)
    afterBroken.open()
    await set.reaches(broken.length + 2)
    await set.session.reads(HEADLINES.working, WORKING)
    await set.session.moves('▶ Ship it', WORKING)
    afterEmpty.open()
    await set.session.turnEnds(1)
    await set.session.reads(`${HEADLINES.left} Continue`)
    await set.session.moves('○ Ship it')
  })

  test('control codes in a step and a description do not take the strip away or uncover a secret', async t => {
    const set = await stage(t)
    const away = set.held()
    const spoiled = 'Send API_TOKEN=Zq7Xw9\u001b[31mKp4Lm2\u0000 now'
    set.model.script('#go', [calls(todos([spoiled, 'in_progress'], ['\u001b[2JShip\u0000 \u202eit', 'pending'])), calls(agent(spoiled, 'SUB1 work', { run_in_background: true })), says('Started.')])
    set.model.script('SUB1', [{ ...away.reply, say: 'Done.' }])
    await set.session.ask(REQUEST)
    await set.reaches(0, 'SUB1')
    await set.session.reads('⏳ Waiting on: a helper Check status')
    const first = restIn(await set.session.pressKey('move:', 0))
    assert.ok(first.includes('○ Send API_TOKEN=[hidden] now'), first)
    assert.ok(!first.includes('Zq7'), first)
    const second = restIn(await set.session.pressKey('move:', 1))
    assert.ok(second.includes('○ Ship it'), second)
  })

  test('code saved in the middle of a turn reloads, keeps the steps and goes on following them', async t => {
    const set = await stage(t, { side: judged(FINISHED), ...watched(CURRENT) })
    const middle = set.held({ say: 'More to do.' })
    set.model.script('#go', [calls(todos(['Read it', 'in_progress'], ['Build it', 'pending'], ['Ship it', 'pending'])), middle.reply])
    set.model.script('#more', [calls(todos(['Read it', 'completed'], ['Build it', 'completed'], ['Ship it', 'completed'])), says('Merged.')])
    set.session.say(REQUEST)
    await set.reaches(1)
    try {
      fs.writeFileSync(set.file(path.join('session-strip', 'hooks', 'register.tsx')), `${CURRENT}\n`)
      await set.session.reads(`${HEADLINES.working} Reading it`, WORKING)
      await set.session.moves('▶ Read it ○ Build it ○ Ship it', WORKING)
    } finally {
      middle.open()
    }
    await set.session.turnEnds(1)
    await reload(set, `${CURRENT}\n`)
    await set.session.reads(`${HEADLINES.left} Continue`)
    await set.session.moves('○ Read it ○ Build it ○ Ship it')
    await set.session.ask('and the rest #more')
    await set.session.reads(HEADLINES.done)
    await set.session.moves('✓ Read it ✓ Build it ✓ Ship it')
  })

  test('long and unicode words are kept short and drawn whole characters', async t => {
    const set = await stage(t)
    const away = set.held()
    set.model.script('#go', [
      calls(todos([`Rebuild 頁面 مرحبا 🚀 ${'very '.repeat(80)}long page`, 'in_progress'], ['🚀'.repeat(500), 'pending'])),
      calls(agent('頁'.repeat(400), 'SUB1 work', { run_in_background: true })),
      says(`${'ö'.repeat(5000)}.`),
    ])
    set.model.script('SUB1', [{ ...away.reply, say: 'Done.' }])
    set.model.script('#more', [says(`${'Ünï '.repeat(1000)}done?`)])
    const isWhole = tree => {
      const lines = linesIn(tree)
      assert.deepEqual(lines.filter(line => [...line].length > LONGEST_DRAWN || BROKEN_CHARACTER.test(line)), [])
      return linesIn(tree, true)
    }
    await set.session.ask(`${REQUEST} ${'🚀 頁面 '.repeat(3000)}`)
    await set.reaches(0, 'SUB1')
    const waiting = isWhole(await set.session.drawn(words => words.startsWith('⏳')))
    assert.match(waiting[0], /^⏳ Waiting on: 頁+…$/)
    isWhole(await set.session.pressKey('move:', 0))
    isWhole(await set.session.pressKey('move:', 1))
    await set.session.ask('and the rest #more')
    assert.match(isWhole(await set.session.drawn(words => words.startsWith(HEADLINES.needs)))[1], /^→ Ünï .*….*done\?$/)
  })

  test('secrets in every place a turn has words never reach the screen or the small model', async t => {
    const token = ['ghp', 'FAKE1234'.repeat(4)].join('_')
    const word = 'fake-hunter2'
    const leak = /FAKE1234|hunter2/
    const set = await stage(t, { side: judged(LEFT), planTool: true, allow: 'Bash,Agent,AskUserQuestion,mcp__ccd_turn__update_plan' })
    const secrets = `password=${word} and ${token}`
    const plan = { name: 'mcp__ccd_turn__update_plan', input: { items: [{ content: `Use token ${token} once`, status: 'completed' }, { content: `Set password=${word} on the server`, status: 'in_progress' }] } }
    set.model.script('#go', [
      calls(plan),
      { say: `The password is ${word} on the old server.`, tools: [bash(`echo ${token}`, `Call https://admin:${word}@example.invalid/path`)] },
      calls(agent(`Check API_KEY=${token}`, 'SUB1 look', { run_in_background: false })),
      calls(ask(`Is the password ${word} still right?`)),
      says(`All set, the secret is ${word} now.`),
    ])
    set.model.script('SUB1', [says(`Looked at ${secrets}.`)])
    set.session.say(`${REQUEST} using ${secrets}`)
    const permission = await until('the question', () => set.session.permissions[0])
    await set.session.reads(`${HEADLINES.needs} → Is the password [hidden] still right?`, WORKING)
    const { input } = permission.request
    set.session.respond(permission, { behavior: 'allow', updatedInput: { ...input, answers: { [input.questions[0].question]: 'Red' } } })
    await set.session.turnEnds(1)
    assert.doesNotMatch(JSON.stringify(await set.session.drawn((_, tree) => restIn(tree) === `${HEADLINES.left} Continue`)), leak)
    assert.doesNotMatch(JSON.stringify(await set.session.pressKey('move:', 0)), leak)
    assert.doesNotMatch(JSON.stringify(await set.session.pressKey('move:', 1)), leak)
    await until('the small model to read the closing message', () => set.model.asked.some(request => (request.tools?.length ?? 0) <= 1 && JSON.stringify(request).includes(LEFT)))
    const toldSmall = set.model.asked.filter(request => (request.tools?.length ?? 0) <= 1).map(request => JSON.stringify(request.messages))
    assert.ok(toldSmall.some(words => words.includes('All set, the secret is [hidden]')))
    assert.doesNotMatch(toldSmall.join(), leak)
  })
})
