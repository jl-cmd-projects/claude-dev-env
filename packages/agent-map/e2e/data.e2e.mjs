import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { describe, test } from 'node:test'

import { AGENT_MAP, SESSION_STRIP, buttonsIn, headlineIn, labelsIn, nodesOf, sleep, textIn, until } from './session.mjs'
import { agent, ask, bash, calls, fold, labels, read, says, stage, stepsShown, todos, write } from './stage.mjs'

const REQUEST = 'rebuild checkout for phone shoppers #go'
const WORKING = { isWorking: true }

const openMove = async (session, index = 0, options = {}) => {
  await fold(session, options)
  return session.pressKey('move:', index, options)
}

const everyPress = async (session, options = {}) => {
  const seen = []
  const keep = tree => seen.push(JSON.stringify(tree))
  await fold(session, options)
  keep(await session.render(options))
  const count = buttonsIn(await session.render(options), 'move:').length
  for (let index = 0; index < count; index += 1) {
    keep(await session.pressKey('move:', index, options))
    const rows = buttonsIn(await session.render(options), 'step:').length
    for (let row = 0; row < rows; row += 1) {
      keep(await session.pressKey('step:', row, options))
      for (let part = 0; part < buttonsIn(await session.render(options), 'part:').length; part += 1) keep(await session.pressKey('part:', part, options))
    }
    for (let each = 0; each < buttonsIn(await session.render(options), 'bead:').length; each += 1) keep(await session.pressKey('bead:', each, options))
    await fold(session, options)
  }
  return seen.join('\n')
}

describe('live desktop: what goes into the map', { concurrency: 4 }, () => {
  test('every tool is drawn as its kind and grouped by its place', async t => {
    const set = await stage(t, {
      notesTool: true,
      allow: 'Bash,Read,Edit,Write,Grep,Glob,NotebookEdit,Skill,TodoWrite,mcp__team_notes__look_up',
      files: {
        'src/pay.ts': 'old',
        'src/tax.ts': 'old',
        'tests/pay.test.ts': 'old',
        'tests/tax.test.ts': 'old',
        'README.md': 'old',
        'NOTES.md': 'old',
        'one.json': '{}',
        'two.yaml': 'a: 1',
        '.github/workflows/check.yml': 'on: push',
        '.github/workflows/ship.yml': 'on: push',
        'book.ipynb': JSON.stringify({ cells: [{ cell_type: 'code', id: 'one', source: 'x', metadata: {}, outputs: [], execution_count: null }], metadata: {}, nbformat: 4, nbformat_minor: 5 }),
        '.claude/skills/tidy-up/SKILL.md': '---\nname: tidy-up\ndescription: tidy the code\n---\nTidy.',
      },
    })
    const both = (first, second) => [calls(read(first)), calls(read(second))]
    set.model.script('#go', [
      calls(todos(['Rebuild the page', 'in_progress'])),
      ...both('src/pay.ts', 'src/tax.ts'),
      ...both('tests/pay.test.ts', 'tests/tax.test.ts'),
      ...both('README.md', 'NOTES.md'),
      ...both('one.json', 'two.yaml'),
      ...both('.github/workflows/check.yml', '.github/workflows/ship.yml'),
      calls({ name: 'Grep', input: { pattern: 'old' } }),
      calls({ name: 'Glob', input: { pattern: '**/*.ts' } }),
      calls(read('book.ipynb')),
      calls({ name: 'NotebookEdit', input: { notebook_path: set.file('book.ipynb'), cell_id: 'one', new_source: 'y' } }),
      calls(write('src/new.ts')),
      calls(bash('git init -q .', 'Start version history')),
      calls(bash('git status', 'Show the history state')),
      calls(bash('gh --version', 'Ask the code host')),
      calls(bash('curl -s http://127.0.0.1:1/', 'Fetch the local page')),
      calls(bash('pytest --version', 'Run the test runner')),
      calls({ name: 'Skill', input: { skill: 'tidy-up' } }),
      calls({ name: 'mcp__team_notes__look_up', input: {} }),
      calls({ name: 'ToolSearch', input: { query: 'select:WebFetch', max_results: 1 } }),
      says('Done.'),
    ])
    await set.session.ask(REQUEST)
    let tree = await set.session.pressKey('move:', 0)
    while (buttonsIn(tree, 'earlier:').length) tree = await set.session.pressKey('earlier:')
    await set.photograph('data-beads')
    tree = await set.session.pressKey('step:', 0)
    const exactly = held => buttonsIn(held, 'earlier').findIndex(each => each.props.key === 'earlier')
    while (exactly(tree) !== -1) tree = await set.session.pressKey('earlier', exactly(tree))
    const parts = labelsIn(tree, 'part:').join('\n')
    await set.photograph('data-parts-by-place')
    for (const expected of [/Read src/, /Read tests/, /Read documents/, /Read settings/, /checks/i, /Read code/, /history/i, /code host|Ask/, /Fetch/, /test runner/i, /tidy-up|skill/i, /look up/i, /book\.ipynb/, /new\.ts/])
      assert.match(parts, expected)
    assert.doesNotMatch(parts, /ToolSearch|TodoWrite/)
    const code = await set.session.pressKey('part:', labelsIn(tree, 'part:').findIndex(label => label.includes('Read code')))
    assert.match(textIn(code) + JSON.stringify(code), /Search the files[\s\S]*Find files|Find files[\s\S]*Search the files/)
  })

  test('a refused tool shows as failed', async t => {
    const set = await stage(t)
    set.model.script('#go', [calls({ name: 'WebFetch', input: { url: 'https://example.invalid/page', prompt: 'read' } }), says('Done.')])
    set.session.say(REQUEST)
    await until('the prompt', () => set.session.permissions[0])
    set.session.respond(set.session.permissions[0], { behavior: 'deny', message: 'no' })
    await set.session.turnEnds(1)
    assert.deepEqual(labelsIn(await openMove(set.session), 'bead:'), ['✕ Open a web page failed'])
  })

  test('task tools fill, move, rename and delete the steps', async t => {
    const set = await stage(t, { tasks: 'task', allow: 'TaskCreate,TaskUpdate,Read' })
    const stop = set.held()
    const create = subject => ({ name: 'TaskCreate', input: { subject, description: subject, activeForm: subject } })
    const update = (taskId, extra) => ({ name: 'TaskUpdate', input: { taskId, ...extra } })
    set.model.script('#go', [
      calls(create('Measure the page')),
      calls(create('Rebuild the page')),
      calls(create('Publish the page')),
      calls(update('1', { status: 'in_progress' })),
      calls(update('1', { status: 'completed' })),
      calls(update('2', { status: 'in_progress', subject: 'Rebuild the checkout' })),
      calls(update('3', { status: 'deleted' })),
      calls(update('99', { status: 'completed' })),
      stop.reply,
    ])
    set.session.say(REQUEST)
    await set.reaches(8)
    assert.deepEqual(await stepsShown(set.session, WORKING), ['✓ Measure page', '▶ Rebuild checkout'])
    stop.open()
    await set.session.turnEnds(1)
  })

  test('the desktop plan tool moves steps by place, and replaced work stays on the route', async t => {
    const set = await stage(t, { planTool: true, allow: 'Read,mcp__ccd_turn__update_plan', files: { 'a.ts': 'x' } })
    const plan = input => ({ name: 'mcp__ccd_turn__update_plan', input })
    const stop = set.held()
    set.model.script('#go', [
      calls(plan({ items: [{ content: 'Measure the page', status: 'in_progress' }, { content: 'Rebuild the page', status: 'pending' }, { content: 'Publish the page', status: 'pending' }] })),
      calls(read('a.ts')),
      calls(plan({ advance: true })),
      calls(plan({ start: 3, done: [2] })),
      calls(plan({ items: [{ content: 'Check the phones', status: 'in_progress' }, { content: 'Write the notes', status: 'in_progress' }] })),
      stop.reply,
    ])
    set.session.say(REQUEST)
    await set.reaches(5)
    const rows = await stepsShown(set.session, WORKING)
    assert.ok(rows.includes('✓ Measure page'), String(rows))
    assert.equal(rows.filter(row => row.startsWith('▶')).length, 1, String(rows))
    stop.open()
    await set.session.turnEnds(1)
  })

  test('a new request starts fresh, a short reply does not, and a slash command becomes the request', async t => {
    const set = await stage(t, { files: { 'a.ts': 'x', 'b.ts': 'x', '.claude/commands/tidy.md': 'Please tidy $ARGUMENTS #tidy' } })
    set.model.script('#go', [calls(todos(['Measure the page', 'in_progress'])), { say: 'The cache never expires on phones.', tools: [read('a.ts')] }, calls(todos(['Measure the page', 'completed'])), says('Done.')])
    set.model.script('#new', [calls(read('b.ts')), says('Done.')])
    set.model.script('#tidy', [calls(read('a.ts')), says('Done.')])
    const route = async () => {
      await fold(set.session)
      return textIn(await set.session.render())
    }
    const opened = async () => {
      await openMove(set.session)
      return textIn(await set.session.pressKey('step:', 0))
    }
    await set.session.ask(REQUEST)
    await set.session.ask('yes please')
    assert.match(await route(), /Measure page/)
    assert.match(await opened(), /Learned: The cache never expires/)
    await set.session.ask('rewrite the receipts email for new shoppers #new')
    assert.match(await route(), /rewrite receipts email/)
    assert.doesNotMatch(await opened(), /cache never expires|Measure page/)
    await set.session.ask('/tidy check the sign in page code today')
    assert.match(await route(), /check sign/)
  })

  test('with both strips loaded, the other strip is hidden only while the map is busy', async t => {
    const set = await stage(t, { plugins: [SESSION_STRIP, AGENT_MAP] })
    const away = set.held()
    set.model.script('#go', [calls(agent('Trace the triggers', 'SUB1 trace', { run_in_background: true })), says('The helper is away.'), says('All done.')])
    set.model.script('SUB1', [{ ...away.reply, say: 'Traced.' }])
    await set.session.ask(REQUEST)
    const waiting = textIn(await set.session.drawn(words => words.startsWith('Waiting on')))
    assert.match(waiting, /^Waiting on Trace the triggers /)
    assert.doesNotMatch(waiting, /[⏳❔✅]/u)
    await set.photograph('both-waiting')
    away.open()
    await set.session.turnEnds(2)
    await set.session.drawn(words => /[⏳❔✅]/u.test(words) && words.includes('rebuild checkout'))
    await set.photograph('both-after')
  })

  test('clearing the conversation empties the map', async t => {
    const set = await stage(t)
    set.model.script('#go', [calls(todos(['Rebuild the page', 'in_progress']))])
    await set.session.ask(REQUEST)
    assert.notEqual(textIn(await set.session.render()), '')
    await set.session.ask('/clear')
    assert.equal(textIn(await set.session.render()), '')
  })

  test('a background report does not replace the request', async t => {
    const set = await stage(t)
    set.model.script('#go', [calls(bash('sleep 2', 'Wait a little', { run_in_background: true })), says('Started.')])
    await set.session.ask(REQUEST)
    await set.session.turnEnds(2)
    assert.match(textIn(await set.session.render()), /(Testing|Reading): rebuild checkout/)
  })

  test('secrets never reach the screen or the small model', async t => {
    const token = ['ghp', 'FAKE1234'.repeat(4)].join('_')
    const word = 'fake-hunter2'
    const set = await stage(t, { side: () => labels({ adds: `Sign in with password=${word}`, now: `Sending ${token}`, learned: `The token is ${token}`, group: `password=${word}` }) })
    set.model.script('#go', [
      calls(todos([`Set password=${word} on the server`, 'in_progress'], [`Use token ${token} once`, 'pending'])),
      { say: `The password is ${word} on the old server.`, tools: [bash(`echo ${token}`, `Deploy with password=${word} and ${token}`)] },
      calls(bash(`curl -u admin:${word} http://127.0.0.1:1/`, `Call https://admin:${word}@example.invalid/path`)),
      calls(agent(`Check API_KEY=${token}`, 'SUB1 look', { run_in_background: false })),
      calls(ask(`Is the password ${word} still right?`)),
      says(`All set, the secret is ${word} now.`),
    ])
    set.model.script('SUB1', [says('Looked.')])
    set.session.say(`${REQUEST} using password=${word} and ${token}`)
    await until('the question', () => set.session.permissions[0])
    const asking = JSON.stringify(await set.session.pressKey('needs', 0, WORKING))
    const [permission] = set.session.permissions
    set.session.respond(permission, { behavior: 'allow', updatedInput: { ...permission.request.input, answers: { [permission.request.input.questions[0].question]: 'Red' } } })
    await set.session.turnEnds(1)
    await sleep(2500)
    const drawn = asking + (await everyPress(set.session))
    assert.match(drawn, /\[hidden\]/)
    assert.doesNotMatch(drawn, /FAKE1234|hunter2/)
    const sent = set.model.asked.filter(request => (request.tools?.length ?? 0) <= 1).map(request => JSON.stringify(request.messages))
    assert.ok(sent.length > 0)
    assert.doesNotMatch(sent.join('\n'), /FAKE1234|hunter2/)
  })

  test('long and unicode words are kept short and drawn whole characters', async t => {
    const long = `Rebuild 頁面 مرحبا 🚀 ${'very '.repeat(80)}long page`
    const set = await stage(t, { side: () => labels({ adds: '🚀'.repeat(500), now: 'Rebuilding '.repeat(100), learned: '頁'.repeat(900), group: 'x'.repeat(900) }) })
    set.model.script('#go', [calls(todos([long, 'in_progress'])), { say: `${'ö'.repeat(5000)}.`, tools: [bash('touch made', `${'🚀'.repeat(400)} go`)] }, says(`${'Ünï '.repeat(4000)}done?`)])
    await set.session.ask(`${REQUEST} ${'🚀 頁面 '.repeat(3000)}`)
    await sleep(2500)
    const drawn = await everyPress(set.session)
    for (const tree of drawn.split('\n')) {
      for (const node of nodesOf(JSON.parse(tree))) {
        for (const child of node.children ?? []) if (typeof child === 'string') assert.ok([...child].length <= 220, `${[...child].length}: ${child.slice(0, 60)}`)
        if (node.props?.label) assert.ok([...node.props.label].length <= 220, node.props.label.slice(0, 60))
      }
    }
    assert.doesNotMatch(drawn, /[\ud800-\udbff](?![\udc00-\udfff])|\\ud[89ab][0-9a-f]{2}(?!\\ud[c-f])/i)
    await set.photograph('data-unicode')
  })

  test('every width draws every press', async t => {
    const set = await stage(t, { files: { 'a.ts': 'x' } })
    set.model.script('#go', [calls(todos(['Measure the page', 'completed'], ['Rebuild the page', 'in_progress'], ['Publish the page', 'pending'])), calls(read('a.ts')), calls(bash('ls /no/such/place', 'Run the tests')), says('Done.')])
    await set.session.ask(REQUEST)
    for (const columns of [1, 20, 40, 71, 72, 100, 240]) {
      const drawn = await everyPress(set.session, { columns })
      assert.match(drawn, /Rebuild/, `${columns} columns`)
    }
    for (const columns of [30, 50, 100, 240]) {
      await openMove(set.session, 1, { columns })
      await set.photograph(`width-${columns}-open`, { columns })
    }
  })

  for (const surface of ['vscode', 'mobile']) {
    test(`the ${surface} surface gets the same rows without pictures, and they press`, async t => {
      const set = await stage(t, { surface, files: { 'a.ts': 'x' } })
      set.model.script('#go', [calls(todos(['Rebuild the page', 'in_progress'])), calls(read('a.ts')), says('Done.')])
      await set.session.ask(REQUEST)
      const open = await openMove(set.session)
      assert.deepEqual(labelsIn(open, 'step:'), ['○ Rebuild page'])
      assert.equal(nodesOf(open).filter(node => node.type === 'Svg').length, 0)
      const step = await set.session.pressKey('step:', 0)
      assert.deepEqual(labelsIn(step, 'part:'), ['⌕ Read a.ts'])
      assert.match(textIn(await set.session.pressKey('part:', 0)), /Read a\.ts/)
      await set.photograph(`surface-${surface}`)
    })
  }

  for (const [name, side] of [
    ['garbage', () => ({ text: 'I am not JSON { nope' })],
    ['failing', () => ({ status: 500 })],
    ['wrongly shaped', () => ({ text: '{"adds":5,"moves":"all","now":null,"steps":[null,{"number":"x"}],"learned":[],"group":{}}' })],
  ]) {
    test(`a ${name} small model leaves the map drawing from the plan`, async t => {
      const set = await stage(t, { side })
      const stop = set.held()
      set.model.script('#go', [calls(todos(['Rebuild the login code', 'in_progress'])), stop.reply])
      set.session.say(REQUEST)
      await set.reaches(1)
      await sleep(3000)
      const tree = await set.session.render(WORKING)
      assert.equal(headlineIn(tree), 'Rebuilding login code')
      assert.equal(buttonsIn(tree, 'move:').length, 1)
      assert.doesNotMatch(textIn(tree), /undefined|null|\[object/)
      stop.open()
      await set.session.turnEnds(1)
    })
  }

  test('a small model that never answers does not hold up the turn', async t => {
    const never = new Promise(() => {})
    const set = await stage(t, { side: () => ({ hold: never }) })
    set.model.script('#go', [calls(todos(['Rebuild the login code', 'in_progress'])), says('Done.')])
    const started = Date.now()
    await set.session.ask(REQUEST)
    assert.ok(Date.now() - started < 15_000)
    assert.match(textIn(await set.session.render()), /^Paused/)
  })

  test('the small model is asked at most once a minute between milestones, and can open a new named step', async t => {
    let asks = 0
    const set = await stage(t, {
      files: { 'a.ts': 'x' },
      side: () => {
        asks += 1
        return labels(asks === 1 ? { group: 'Fix sign in', learned: 'The cookie expires too early' } : { group: 'Ship the receipts', isNewGroup: true })
      },
    })
    const first = set.held()
    const second = set.held()
    const third = set.held()
    const more = count => Array.from({ length: count }, () => calls(read('a.ts')))
    set.model.script('#go', [calls(read('a.ts')), { ...first.reply, tools: [read('a.ts')] }, ...more(10), { ...second.reply, tools: [read('a.ts')] }, third.reply])
    set.session.say(REQUEST)
    await until('the first label', () => asks === 1)
    await sleep(500)
    first.open()
    await set.reaches(12)
    await sleep(3000)
    assert.equal(asks, 1)
    assert.deepEqual(await stepsShown(set.session, WORKING), ['▶ Fix sign in'])
    await sleep(58_000)
    second.open()
    await until('the second label', () => asks === 2, 30_000)
    await sleep(1000)
    assert.deepEqual(await stepsShown(set.session, WORKING), ['✓ Fix sign in', '▶ Ship receipts'])
    third.open()
    await set.session.turnEnds(1)
  })

  test('code saved in the middle of a turn reloads and keeps what was drawn', async t => {
    let folder
    const set = await stage(t, {
      files: { 'a.ts': 'x', 'b.ts': 'x' },
      env: { CLAUDE_CODE_PLUGIN_DIR_WATCH: '1' },
      pluginCopy: box => {
        folder = path.join(box.root, 'agent-map')
        fs.cpSync(AGENT_MAP, folder, { recursive: true, filter: source => !/^(e2e|\.claude-plugin[\\/]types)($|[\\/])/.test(path.relative(AGENT_MAP, source)) })
        return folder
      },
    })
    const stop = set.held()
    set.model.script('#go', [calls(read('a.ts')), { ...stop.reply, tools: [read('b.ts')] }, says('Done.')])
    set.session.say(REQUEST)
    await set.reaches(1)
    const loads = () => set.session.debug().split('hooks module agent-map@inline reloaded').length - 1
    const before = loads()
    fs.appendFileSync(path.join(folder, 'hooks', 'register.tsx'), '\n')
    stop.open()
    await set.session.turnEnds(1)
    await until('the reload', () => loads() > before)
    assert.equal(labelsIn(await openMove(set.session), 'bead:').length, 2)
  })
})
