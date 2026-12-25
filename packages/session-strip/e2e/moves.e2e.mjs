import assert from 'node:assert/strict'
import { describe, test } from 'node:test'

import { startModel } from './model.mjs'
import { FINISHED } from '../hooks/strip.ts'
import { buttonsIn, cleanups, movesIn, nodesOf, restIn, sandbox, textIn } from './session.mjs'
import { agent, ask, bash, calls, edit, read, says, stage, todos } from './stage.mjs'
import { hasTmux, startTerminal } from './terminal.mjs'

const WORKING = { isWorking: true }
const REQUEST = 'Fix the signup form on phones. #go'
const GOAL = '⚑ Fix the signup form on phones'
const ACTS = '▶ Understand the request ○ Make the change ○ Check it works'
const PLAN = [['Find the bug', 'in_progress'], ['Rebuild the form', 'pending'], ['Test on phones', 'pending'], ['Tell the team', 'pending']]
const SURFACES = ['desktop', 'vscode', 'mobile']
const WIDTHS = [140, 100, 71, 46, 30]

async function working(t, replies, { say = REQUEST, marker = '#go', ...options } = {}) {
  const set = await stage(t, options)
  set.model.script(marker, [...replies.map(reply => (typeof reply === 'function' ? reply(set) : reply)), set.held().reply])
  set.session.say(say)
  await set.reaches(replies.length, marker)
  return set
}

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

async function opened(set, index, options = WORKING) {
  await set.session.drawn((_, tree) => movesIn(tree).includes('▶'), options)
  return set.session.pressKey('move:', index, options)
}

describe('live moves', { concurrency: 8 }, () => {
  for (const surface of ['desktop', 'vscode', 'mobile'])
    test(`the line under working says what the current step is on ${surface}`, async t => {
      const set = await working(t, [calls(todos(...PLAN))], { surface })
      await set.session.reads('⚙️ I am working Finding bug', WORKING)
      assert.equal(await set.session.row({ ...WORKING, columns: 30 }), '⚙️ I am working Finding bug')
    })

  for (const surface of ['desktop', 'vscode', 'mobile'])
    test(`three moves show the current one and the goal, with one bar piece for each step on ${surface}`, async t => {
      const set = await working(t, [calls(todos(...PLAN))], { surface })
      const row = `▶ Find bug ○ Rebuild form ○ Tell team ${GOAL}`
      assert.deepEqual(barsIn(await set.session.moves(row, WORKING)), ['suggestion', 'promptBorder', 'promptBorder', 'promptBorder'])
      for (const columns of [140, 71, 46, 30]) assert.equal(movesIn(await set.session.render({ ...WORKING, columns })), row)
    })

  test('the moves give way to the status and the line when rows run out', async t => {
    const set = await working(t, [calls(todos(...PLAN))])
    await set.session.moves(`▶ Find bug ○ Rebuild form ○ Tell team ${GOAL}`, WORKING)
    assert.equal(textIn(await set.session.render({ ...WORKING, rows: 3 })), '⚙️ I am working Finding bug')
  })

  test('a finished verdict marks every move done, with or without a plan', async t => {
    for (const [replies, moves] of [[[], '✓ Understand the request ✓ Make the change ✓ Check it works'], [[calls(todos(['Build it', 'completed'], ['Ship it', 'in_progress']))], '✓ Build it ✓ Ship it']]) {
      const set = await stage(t, { side: () => ({ text: FINISHED }) })
      set.model.script('#go', [...replies, says('Merged.')])
      await set.session.ask(REQUEST)
      await set.session.moves(`${moves} ${GOAL}`)
    }
  })

  test('with no plan and no answer from the small model the line comes from the request', async t => {
    const set = await working(t, [], { side: () => ({ status: 500 }) })
    await set.session.reads('⚙️ I am working Fixing signup form on phones', WORKING)
    await set.session.moves(`${ACTS} ${GOAL}`, WORKING)
  })

  test('with every step finished the line says it is finishing up', async t => {
    const set = await working(t, [calls(todos(['Find the bug', 'completed']))])
    await set.session.reads('⚙️ I am working Finishing up', WORKING)
    await set.session.moves(`▶ Find bug ${GOAL}`, WORKING)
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

  test('a chat message is never the goal or the line', async t => {
    const set = await working(t, [], { say: 'thanks, the checks look good to me #hi', marker: '#hi' })
    await set.session.reads('⚙️ I am working Working on your request', WORKING)
    await set.session.moves(ACTS, WORKING)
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

  test('a new request closes the move that was open', async t => {
    const set = await working(t, [calls(todos(...PLAN))])
    await opened(set, 0)
    await set.session.interrupt()
    set.model.script('#next', [set.held().reply])
    set.session.say('Rebuild the checkout page. #next')
    const tree = await set.session.drawn(words => words.includes('⚑ Rebuild the checkout page'), WORKING)
    assert.ok(!textIn(tree).includes('Close'), textIn(tree))
  })

  test('nothing is drawn under a survey while the moves are there', async t => {
    const set = await working(t, [calls(todos(...PLAN))])
    await opened(set, 0)
    assert.equal(await set.session.row({ ...WORKING, props: { hasSurvey: true } }), '')
    assert.equal(await set.session.row({ props: { hasSurvey: true } }), '')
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
      assert.ok(restIn(await set.session.pressKey(more, 0, WORKING)).endsWith(`${whole} ✕ Close`))
      await set.session.pressKey('close', 0, WORKING)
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
    for (const [index, words] of ['✓ Read form.ts', '✕ Run the tests failed', '✓ Edit form.ts', '✓ Helper: Trace it'].entries()) {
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
    const tree = await set.session.pressKey('move:', 0, WORKING)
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
        const options = { ...WORKING, columns }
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
        const options = { ...WORKING, columns }
        const press = stepping(set, options)
        const shut = await set.session.pressKey('move:', 0, options)
        const detail = await press(shut, 'step:')
        keeps(shut, detail)
        assert.ok(textIn(detail).includes('▶ Find the bug ▾'), textIn(detail))
        assert.ok(textIn(detail).includes('Find the bug Learned: The form breaks when the name is empty. ✓ Read'), textIn(detail))
        assert.ok(textIn(detail).includes('✕ Run the tests failed'), textIn(detail))
        const part = await press(detail, 'part:')
        keeps(detail, part)
        assert.deepEqual(buttonsIn(part, 'action:').map(action => action.props.label), ['Read one.ts', 'Read two.ts'])
        const lit = await press(part, 'action:', 1)
        keeps(part, lit)
        assert.ok(textIn(lit).includes('✓ Read two.ts Find the bug'), textIn(lit))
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
        await terminal.shows(step)
        await terminal.shows(/✕ Close/)
        stays(`${columns} columns, ${move} open`)
        await terminal.click(move === 'Tell team' ? '✕ Close' : move)
        await terminal.gone(/✕ Close/)
        stays(`${columns} columns, ${move} closed`)
      }
    }
  })
})
