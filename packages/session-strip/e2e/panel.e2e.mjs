import assert from 'node:assert/strict'
import { describe, test } from 'node:test'

import { FINISHED } from '../hooks/strip.ts'
import { hasTmux, startTerminal } from './terminal.mjs'
import { startModel } from './model.mjs'
import { photographTerminal } from './render.mjs'
import { buttonsIn, cleanups, labelsIn, nodesOf, textIn } from './session.mjs'
import { bash, calls, edit, labels, read, says, stage, todos, write } from './stage.mjs'

const REQUEST = 'rebuild checkout for phone shoppers #go'
const FILES = { 'src/a.ts': 'old', 'src/b.ts': 'old', 'docs/notes.md': 'old' }
const plan = (measure, rebuild, publish) => todos(['Measure the page', measure], ['Rebuild the page', rebuild], ['Publish the page', publish])
const faded = node => nodesOf(node).some(each => each.type === 'Svg' && each.props.source.includes('opacity="0.28"'))

const judged = request => (JSON.stringify(request).includes('Steps to label') ? { text: '{}' } : { text: FINISHED })

async function walked(t, options = {}) {
  const set = await stage(t, { files: FILES, side: judged, ...options })
  set.model.script('#go', [
    calls(plan('in_progress', 'pending', 'pending')),
    calls(read('src/a.ts')),
    calls(read('src/b.ts')),
    calls(plan('completed', 'in_progress', 'pending')),
    calls(read('src/a.ts')),
    { say: 'The cache never expires on phones.', tools: [edit('src/a.ts', 'old', 'new')] },
    calls(edit('src/b.ts', 'old', 'new')),
    calls(bash('ls /no/such/place', 'Run the tests')),
    says('Done.'),
  ])
  await set.session.ask(REQUEST)
  return set
}

const pressLabel = async (session, prefix, label) => {
  const tree = await session.render()
  const button = buttonsIn(tree, prefix).find(each => each.props.label.includes(label))
  assert.ok(button, `${prefix} ${label} in ${labelsIn(tree, prefix)}`)
  await session.press(button)
  return session.render()
}

describe('live desktop: every press of the route', { concurrency: 4 }, () => {
  test('the closed map is three moves with one bar segment per step, and a move opens and closes', async t => {
    const { session, photograph } = await walked(t)
    const closed = await session.render()
    assert.deepEqual(labelsIn(closed, 'move:'), ['✓ Measure page', '✕ Rebuild page · failed', '○ Publish page'])
    assert.equal(buttonsIn(closed).length, 3)
    await photograph('panel-closed')
    const open = await session.pressKey('move:', 1)
    assert.deepEqual(labelsIn(open, 'step:'), ['✕ Rebuild page · failed'])
    await photograph('panel-move-open')
    const again = await session.pressKey('move:', 1)
    assert.equal(buttonsIn(again, 'step:').length, 0)
  })

  test('each action is a bead, a bead opens its plain label and fades the others, and a second press hides it', async t => {
    const { session, photograph } = await walked(t)
    const open = await session.pressKey('move:', 1)
    assert.deepEqual(labelsIn(open, 'bead:'), ['⌕ Read a.ts', '✎ Edit a.ts', '✎ Edit b.ts', '✕ Run the tests failed'])
    assert.ok(!faded(open))
    const detail = await session.pressKey('bead:', 3)
    assert.match(textIn(detail), /Run the tests failed/)
    assert.ok(faded(detail))
    await photograph('panel-bead-open')
    const hidden = await session.pressKey('bead:', 3)
    assert.doesNotMatch(textIn(hidden), /Run the tests failed/)
    assert.ok(!faded(hidden))
  })

  test('a step shows its title, what was learned and its parts, a part its actions, an action its detail', async t => {
    const { session, photograph } = await walked(t)
    await session.pressKey('move:', 1)
    const step = await session.pressKey('step:', 0)
    assert.match(textIn(step), /Rebuild the page.*Learned: The cache never expires on phones\./)
    assert.deepEqual(labelsIn(step, 'part:'), ['⌕ Read a.ts ✓', '✎ Edit src ✓', '✕ Run the tests failed'])
    await photograph('panel-step-open')
    const part = await pressLabel(session, 'part:', 'Edit src')
    assert.deepEqual(labelsIn(part, 'action:'), ['✎ Edit a.ts ✓', '✎ Edit b.ts ✓'])
    const action = await session.pressKey('action:', 1)
    assert.match(textIn(action), /Edit b\.ts.*Edit b\.ts/)
    await photograph('panel-part-action-open')
    const shut = await session.pressKey('action:', 1)
    assert.equal(textIn(shut).match(/Edit b\.ts/g).length, 1)
  })

  test('a part with one action opens that action at once', async t => {
    const { session } = await walked(t)
    await session.pressKey('move:', 1)
    await session.pressKey('step:', 0)
    const only = await pressLabel(session, 'part:', 'Run the tests')
    assert.match(textIn(only), /Run the tests failed/)
    assert.equal(buttonsIn(only, 'action:').length, 0)
  })

  test('the cross folds everything and only then leaves, and no other views are offered', async t => {
    const { session, photograph } = await walked(t)
    assert.equal(buttonsIn(await session.render(), 'all-steps').length, 0)
    const open = await session.pressKey('move:', 1)
    assert.equal(buttonsIn(open, 'views').length + buttonsIn(open, 'view:').length, 0)
    await session.pressKey('step:', 0)
    const closed = await session.pressKey('all-steps')
    assert.equal(buttonsIn(closed).length, 3)
    assert.doesNotMatch(textIn(closed), /Timeline|Places|Branches|⋯/)
    await photograph('panel-folded')
  })

  test('six or more of one kind stack into one tile that opens and folds', async t => {
    const set = await stage(t, { files: FILES })
    set.model.script('#go', [...Array.from({ length: 8 }, () => calls(read('src/a.ts'))), says('Read it.')])
    await set.session.ask(REQUEST)
    const stacked = await set.session.pressKey('move:', 0)
    assert.deepEqual(labelsIn(stacked, 'run:'), ['⌕ looked'])
    assert.equal(buttonsIn(stacked, 'bead:').length, 0)
    await set.photograph('panel-stacked')
    const open = await set.session.pressKey('run:')
    assert.equal(buttonsIn(open, 'bead:').length, 8)
    assert.deepEqual(labelsIn(open, 'run:'), ['−'])
    await set.photograph('panel-stack-open')
    const folded = await set.session.pressKey('run:')
    assert.equal(buttonsIn(folded, 'bead:').length, 0)
  })

  test('a long ribbon, a long stack and a long part keep the newest and Earlier brings back the rest', async t => {
    const set = await stage(t, { files: FILES })
    const one = todos(['Rebuild the page', 'in_progress'])
    const mixed = Array.from({ length: 30 }, (_, index) => calls(index % 2 ? read('src/a.ts') : bash(`touch made-${index}`, `Make marker ${index}`)))
    set.model.script('#go', [calls(one), ...mixed, says('Done.')])
    set.model.script('#more', [...Array.from({ length: 30 }, () => calls(read('src/b.ts'))), says('Done.')])
    await set.session.ask(REQUEST)
    const cut = await set.session.pressKey('move:', 0)
    assert.equal(buttonsIn(cut, 'bead:').length, 24)
    assert.equal(buttonsIn(cut, 'earlier:').length, 1)
    await set.photograph('panel-earlier')
    const whole = await set.session.pressKey('earlier:')
    assert.equal(buttonsIn(whole, 'bead:').length, 30)
    assert.equal(buttonsIn(whole, 'earlier:').length, 0)

  })

  test('a long stack and a long part keep the newest and Earlier brings back the rest', async t => {
    const set = await stage(t, { files: FILES })
    set.model.script('#go', [...Array.from({ length: 30 }, () => calls(read('src/b.ts'))), says('Done.')])
    await set.session.ask(REQUEST)
    await set.session.pressKey('move:', 0)
    let open = await set.session.pressKey('run:')
    assert.equal(buttonsIn(open, 'bead:').length, 24)
    assert.equal(buttonsIn(open, 'earlier:run:').length, 1)
    await set.photograph('panel-long-stack-earlier')
    open = await set.session.pressKey('earlier:run:')
    assert.equal(buttonsIn(open, 'bead:').length, 30)
    assert.equal(buttonsIn(open, 'earlier:run:').length, 0)
    await set.session.pressKey('step:')
    const tiles = () => set.session.render().then(tree => buttonsIn(tree, 'action:').length)
    await set.session.pressKey('part:')
    const before = await tiles()
    const exact = buttonsIn(await set.session.render(), 'earlier').find(each => each.props.key === 'earlier')
    await set.session.press(exact)
    assert.ok((await tiles()) > before)
  })

  test('older steps fold into one mark each, a mark opens its step, and planned steps count the rest', async t => {
    const names = Array.from({ length: 16 }, (_, index) => `Move page ${String.fromCharCode(65 + index)}`)
    const listed = at => todos(...names.map((name, index) => [name, index < at ? 'completed' : index === at ? 'in_progress' : 'pending']))
    const set = await stage(t, { files: FILES, side: () => labels({ moves: [{ label: 'Move the site', steps: names.map((_, index) => index + 1) }] }) })
    set.model.script('#go', [...Array.from({ length: 9 }, (_, at) => [calls(listed(at)), calls(read('src/a.ts'))]).flat(), says('Nine moved.')])
    await set.session.ask(REQUEST)
    await set.session.drawn(words => words.includes('Move site'))
    const open = await set.session.pressKey('move:', 0)
    assert.match(textIn(open), /4 earlier/)
    assert.equal(buttonsIn(open, 'fold:').length, 4)
    assert.equal(buttonsIn(open, 'step:').length, 5 + 6)
    assert.deepEqual(labelsIn(open, 'more:steps'), ['+1'])
    await set.photograph('panel-many-steps')
    const older = await set.session.pressKey('fold:', 0)
    assert.equal(buttonsIn(older, 'part:').length, 1)
    assert.equal(buttonsIn(older, 'step:').length, 5 + 6 + 1)
    const all = await set.session.pressKey('more:steps')
    assert.equal(buttonsIn(all, 'more:steps').length, 0)
    const planned = await pressLabel(set.session, 'step:', 'Move page P')
    assert.match(textIn(planned), /Nothing yet/)
  })

  test('every step row carries its mark in the words the desktop draws', async t => {
    const { session, photograph } = await walked(t)
    const done = await session.pressKey('move:', 0)
    assert.deepEqual(labelsIn(done, 'step:'), ['✓ Measure page'])
    const open = await session.pressKey('move:', 1)
    assert.deepEqual(labelsIn(open, 'step:'), ['✕ Rebuild page · failed'])
    assert.ok(buttonsIn(open, 'step:').every(button => button.children.every(child => child.type === 'Text')))
    await photograph('panel-step-marks')
  })

  test('a move with no work yet says Nothing yet', async t => {
    const set = await stage(t)
    set.model.script('#go', [calls(write('made.txt'))])
    await set.session.ask(REQUEST)
    const open = await set.session.pressKey('move:', 2)
    assert.match(textIn(open), /Nothing yet/)
  })

  test('the terminal draws the route in characters and a click opens a move and a step', { skip: !hasTmux() }, async t => {
    const defer = cleanups(t)
    const model = await startModel(defer)
    const terminal = await startTerminal({ defer, model })
    model.script('#go', [calls(todos(['Measure the page', 'in_progress'])), calls(bash('ls', 'List the pages')), says('Listed.')])
    await terminal.type(REQUEST)
    await terminal.shows(/○ Measure page/)
    await terminal.click('○ Measure page', { last: true })
    await terminal.shows(/✕/)
    await photographTerminal('terminal-move-open', terminal.colored(), terminal.size.columns)
    await terminal.click('○ Measure page', { last: true })
    await terminal.shows(/List pages/)
    await photographTerminal('terminal-step-open', terminal.colored(), terminal.size.columns)
    await terminal.click('✕', { wideBefore: 1 })
    await terminal.gone(/✕/)
  })
})
