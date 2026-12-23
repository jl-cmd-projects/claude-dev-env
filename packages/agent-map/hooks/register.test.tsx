import type { On } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import type { Engine } from 'claude-code/testing'

const BAND_PROPS = { hasSurvey: false, isCollapsed: false, isWorking: true, maxRows: 24, bodyColumns: 100, scroll: { offset: 0, bodyRows: 24 }, view: {} }
const SURFACES = ['desktop', 'terminal', 'vscode', 'mobile'] as const
const band = <S extends (typeof SURFACES)[number]>(surface: S, isWorking = true) =>
  ({ plugin: 'agent-map', component: 'AbovePrompt', surface, props: { ...BAND_PROPS, isWorking } }) as const

type Reply = { result?: unknown; text?: string; isError?: boolean; isReadOnly?: boolean }
type Drawn = { type?: string; key?: string; props?: Record<string, unknown>; children?: unknown[] }

const FAKE_TOKEN = ['ghp', 'a1B2'.repeat(9)].join('_')
const LABELS = { adds: 'Sign in that lasts', moves: [], now: 'Fixing the sign in page', steps: [], learned: 'The session cookie expires too early', group: 'Fix sign in', isNewGroup: false }
const answered = (labels: Record<string, unknown>) => ({ value: { isAnswered: true, text: JSON.stringify(labels), usage: {} } }) as never

function engine(on: On, replies: Record<string, Reply> = {}): void {
  on('tool.call', (_, e) => (replies[String((e as { command?: string }).command ?? e.tool)] ?? { result: {}, text: 'fine' }) as never)
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('turn.complete', () => ({ text: '' }))
  on('session.state', (_, e) => ({ status: e.status }))
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)
    return <Box />
  })
}

const call = ($: Engine, input: Record<string, unknown>) => $.tool.call(input as never)
const bash = ($: Engine, command: string, description = command) => call($, { tool: 'Bash', command, description })
const readFile = ($: Engine, path: string) => call($, { tool: 'Read', file_path: path })
const listed = ($: Engine, ...steps: [string, string][]) =>
  call($, { tool: 'TodoWrite', todos: steps.map(([content, status]) => ({ content, status, activeForm: '' })) })
const plan = ($: Engine, ...statuses: string[]) => listed($, ...statuses.map((status, index): [string, string] => [`Step ${'ABCDEFGHIJKLMN'[index]}`, status]))
const task = ($: Engine, taskId: string, status: string) => call($, { tool: 'TaskUpdate', taskId, status })
const say = ($: Engine, text: string) =>
  $.session.append({ door: 'response', origin: { kind: 'model', model: 'm' }, uuid: text, message: { type: 'assistant', role: 'assistant', content: [{ type: 'text', text }] } } as never)
const prompt = ($: Engine, text: string, command?: string) =>
  $.prompt.submit({ text, wait: false, origin: { kind: 'composer' }, ...(command ? { command: { name: command, args: '' } } : {}) } as never)
const startTurn = ($: Engine) => $.turn.start({ text: '', turnId: 't' })
const endTurn = ($: Engine, answer = '', agentId?: string) =>
  $.turn.complete({ answer, reason: 'answer', turnId: 't', durationMs: 1, isAborted: false, ...(agentId ? { agentId } : {}) })

const mounted = ($: Engine, surface: (typeof SURFACES)[number] = 'desktop', isWorking = true) => $.ui.mount(band(surface, isWorking))
type Mounted = Awaited<ReturnType<typeof mounted>>

function shownWords(node: unknown): string[] {
  if (typeof node === 'string') return [node]
  if (typeof node !== 'object' || node === null) return []
  if (Array.isArray(node)) return node.flatMap(shownWords)
  const { type, props = {}, children = [] } = node as Drawn
  if (type === 'Svg') return []
  const inside = children.flatMap(shownWords)
  return type === 'Button' && children.length === 0 ? [String(props['label'] ?? '')] : inside
}
const words = async (ui: Mounted): Promise<string> => shownWords(await ui.drawn()).join(' ').replace(/\s+/g, ' ').trim()
const countWords = (shown: string): number => shown.split(' ').filter(word => /[\p{L}\p{N}]/u.test(word)).length
const buttons = async (ui: Mounted, prefix: string) => (await ui.findAll({ type: 'Button' })).filter(button => button.key?.startsWith(prefix))
const labels = async (ui: Mounted, prefix: string) => (await buttons(ui, prefix)).map(button => String(button.props['label']))
const nowOn = async (ui: Mounted) => (await ui.findAll({ type: 'Text' })).find(text => text.props['size'] === 'title')
const press = async (ui: Mounted, prefix: string, index = 0) => ui.press({ key: (await buttons(ui, prefix))[index]!.key! })
const openSteps = async (ui: Mounted) => press(ui, 'move:')
const stepsShown = async (ui: Mounted): Promise<string[]> => {
  const seen: string[] = []
  for (const move of await buttons(ui, 'move:')) {
    await ui.press({ key: move.key! })
    seen.push(...(await labels(ui, 'step:')))
    await ui.press({ key: move.key! })
  }
  return seen
}
const learnedShown = async (ui: Mounted): Promise<string> => {
  const seen: string[] = []
  for (const move of await buttons(ui, 'move:')) {
    await ui.press({ key: move.key! })
    for (const step of await buttons(ui, 'step:')) {
      await ui.press({ key: step.key! })
      seen.push(await words(ui))
      await ui.press({ key: step.key! })
    }
    await ui.press({ key: move.key! })
  }
  return seen.join(' ')
}

const ANY_DETAIL = /[A-Za-z]\.[a-z]{2}|\$ |\d/
const CHECKOUT_MOVES = [{ label: 'Find the slow parts', steps: [1, 2, 3] }, { label: 'Rebuild them', steps: [4, 5] }, { label: 'Share it with everyone', steps: [6] }]

test('at a glance: what it is doing, what it adds, and three big moves with the current one marked', async ($, on) => {
  const clock = mock.clock(on)
  on('model.complete', () => answered({ ...LABELS, adds: 'A checkout that opens fast', moves: CHECKOUT_MOVES, now: 'Making the pictures smaller' }))
  engine(on)
  await prompt($, 'Can you make the whole checkout page load much faster for people on phones? It is slow today.')
  await listed(
    $,
    ['Read AGENTS.md and the rules', 'completed'],
    ['Measure how slow the page is today', 'completed'],
    ['Pick the simplest plan that works', 'completed'],
    ['Rebuild the slow parts of the page', 'in_progress'],
    ['Prove that nothing else broke', 'pending'],
    ['Publish the finished page', 'pending'],
  )
  await readFile($, '/work/src/checkout.ts')
  await bash($, 'npm run build', 'Build the page')
  await clock.advance(1_500)
  await clock.settle()
  const ui = await mounted($)
  const now = await nowOn(ui)
  expect(now?.text).toBe('Making pictures smaller')
  const shown = await words(ui)
  expect(shown).toBe('Making pictures smaller ✓ Find slow parts ▶ Rebuild them ○ Share it ⚑ Checkout that opens fast')
  expect(shown).not.toMatch(ANY_DETAIL)
  expect(countWords(shown)).toBeLessThanOrEqual(20)
  expect(await ui.find({ type: 'Svg' })).toBeUndefined()
  expect(await buttons(ui, 'step:')).toHaveLength(0)
  await ui.unmount()
})

test('pressing a move shows each step with one bead per action; a bead opens its command, a step its parts, a part its actions', async ($, on) => {
  const clock = mock.clock(on)
  on('model.complete', () => answered({ ...LABELS, moves: [{ label: 'Learn it', steps: [1] }, { label: 'Build login', steps: [2, 3] }, { label: 'Share it', steps: [4] }] }))
  engine(on, { 'npm test': { result: {}, text: '2 tests failed: login', isError: true } })
  await plan($, 'completed', 'completed', 'in_progress', 'pending')
  await readFile($, '/work/src/a.ts')
  await readFile($, '/work/src/b.ts')
  await bash($, 'npm test', 'Run the tests')
  await clock.advance(1_500)
  await clock.settle()
  for (const surface of SURFACES) {
    const ui = await mounted($, surface)
    expect((await labels(ui, 'move:')).map(label => label.replace(/^\W+|,.*/g, ''))).toEqual(['Learn it', 'Build login', 'Share it'])
    await ui.press({ key: 'move:1' })
    expect((await buttons(ui, 'step:')).map(step => step.key)).toEqual(['step:plan:2', 'step:plan:3'])
    expect(await labels(ui, 'step:')).toEqual(surface === 'desktop' ? ['Step B', 'Step C'] : ['✓ Step B', '▶ Step C'])
    expect(await labels(ui, 'bead:')).toEqual(['⌕ Read a.ts', '⌕ Read b.ts', '✕ Run the tests failed'])
    expect(await words(ui)).not.toContain('Read')
    await press(ui, 'bead:', 2)
    expect(await words(ui)).toContain('Run the tests failed')
    await press(ui, 'bead:', 2)
    expect(await words(ui)).not.toContain('Run the tests failed')
    await press(ui, 'step:', 1)
    expect(await labels(ui, 'part:')).toEqual(['⌕ Read src', '✕ Run the tests failed'])
    await press(ui, 'part:', 0)
    expect(await labels(ui, 'action:')).toEqual(['⌕ Read a.ts', '⌕ Read b.ts'])
    await press(ui, 'action:', 1)
    expect(await words(ui)).toContain('Read b.ts')
    await press(ui, 'step:', 1)
    await press(ui, 'part:', 1)
    expect(await words(ui)).toContain('Run the tests failed')
    await press(ui, 'step:', 1)
    expect(await buttons(ui, 'part:')).toHaveLength(2)
    await ui.press({ key: 'move:1' })
    expect(await buttons(ui, 'step:')).toHaveLength(0)
    expect(await words(ui)).not.toContain('Run the tests failed')
    await ui.unmount()
  }
})

test('with no plan the three moves follow the work: understand, make, check', async ($, on) => {
  mock.clock(on)
  engine(on)
  await prompt($, 'Make the login test pass today')
  const ui = await mounted($, 'terminal')
  expect(await labels(ui, 'move:')).toEqual(['▶ Reading: make login test pass', '○ Building: make login test pass', '○ Testing: make login test pass'])
  await bash($, 'npm test')
  expect(await labels(ui, 'move:')).toEqual(['▶ Reading: make login test pass', '○ Building: make login test pass', '○ Testing: make login test pass'])
  await call($, { tool: 'Edit', file_path: '/work/a.ts' })
  await readFile($, '/work/a.ts')
  expect(await labels(ui, 'move:')).toEqual(['✓ Reading: make login test pass', '▶ Building: make login test pass', '○ Testing: make login test pass'])
  await bash($, 'npm test')
  expect(await labels(ui, 'move:')).toEqual(['✓ Reading: make login test pass', '✓ Building: make login test pass', '▶ Testing: make login test pass'])
  await ui.unmount()
})

test('a person presses from the closed map into a step and an action, on every surface, and folds it all', async ($, on) => {
  mock.clock(on)
  engine(on, { 'npm test': { result: {}, text: 'Exit code 1\n2 tests failed: login', isError: true } })
  await prompt($, 'Make the login test pass today')
  await plan($, 'completed', 'in_progress', 'pending')
  await readFile($, '/work/src/login.ts')
  await bash($, 'npm test', 'Run the tests')
  for (const surface of SURFACES) {
    const ui = await mounted($, surface)
    expect(await buttons(ui, 'all-steps')).toHaveLength(0)
    await press(ui, 'move:', 1)
    expect(await buttons(ui, 'views')).toHaveLength(0)
    expect(await labels(ui, 'step:')).toEqual(surface === 'desktop' ? ['Step B'] : ['▶ Step B'])
    await press(ui, 'step:')
    expect(await labels(ui, 'part:')).toEqual(['⌕ Read login.ts', '✕ Run the tests failed'])
    await press(ui, 'part:', 1)
    expect(await words(ui)).toContain('Run the tests failed')
    await ui.press({ key: 'all-steps' })
    expect(await buttons(ui, 'step:')).toHaveLength(0)
    await ui.unmount()
  }
})

test('an opened move colors one bead per action, as a picture on desktop and as a glyph in the terminal', async ($, on) => {
  mock.clock(on)
  engine(on, { 'npm test': { result: {}, isError: true } })
  await plan($, 'in_progress')
  await readFile($, '/work/a.ts')
  await call($, { tool: 'Edit', file_path: '/work/a.ts' })
  await bash($, 'npm test')
  const desktop = await mounted($)
  await desktop.press({ key: 'move:0' })
  const pictures = await desktop.findAll({ type: 'Svg' })
  expect(pictures.map(picture => picture.props['alt'])).toEqual(['⌕ Read a.ts', '✎ Edit a.ts', '✕ npm test failed'])
  expect(pictures.map(picture => /fill="(#\w+)"/.exec(String(picture.props['source']))?.[1])).toEqual(['#7d8896', '#b8841a', '#d63f3f'])
  await desktop.unmount()
  const terminal = await mounted($, 'terminal')
  expect(await terminal.find({ type: 'Svg' })).toBeUndefined()
  expect(await words(terminal)).toContain('▶ Step A ⌕ ✎ ✕')
  await terminal.unmount()
})

test('without the model, now is the current step in plain words, or the kind of work, with no file names', async ($, on) => {
  mock.clock(on)
  on('model.complete', () => {
    throw new Error('the model is away')
  })
  engine(on)
  await prompt($, 'Make the login test pass today')
  const ui = await mounted($)
  expect((await nowOn(ui))?.text).toBe('Reading your request')
  expect(await words(ui)).not.toContain('⚑')
  await readFile($, '/work/login.ts')
  expect((await nowOn(ui))?.text).toBe('Reading: make login test pass')
  await call($, { tool: 'Edit', file_path: '/work/login.ts' })
  expect((await nowOn(ui))?.text).toBe('Changing: make login test pass')
  await listed($, ['Rebuild the login code in src/login.ts', 'in_progress'])
  expect((await nowOn(ui))?.text).toBe('Rebuilding login code')
  await readFile($, '/work/login.ts')
  await listed($, ['Rebuild the login code in src/login.ts', 'completed'])
  expect((await nowOn(ui))?.text).toBe('Finishing: make login test pass')
  await ui.unmount()
})

test('bug 1: after a slash command the goal is the new request', async ($, on) => {
  mock.clock(on)
  engine(on)
  const ui = await mounted($)
  await prompt($, 'Make the login test pass today')
  expect(await words(ui)).not.toContain('⚑')
  await readFile($, '/work/a.ts')
  expect((await nowOn(ui))?.text).toBe('Reading: make login test pass')
  await prompt($, '/review the signup page for bugs', 'review')
  await readFile($, '/work/a.ts')
  expect((await nowOn(ui))?.text).toBe('Reading your request')
  await prompt($, '/fix the signup form for phones', 'fix')
  await readFile($, '/work/a.ts')
  expect((await nowOn(ui))?.text).toBe('Reading your request')
  await prompt($, 'yes')
  expect((await nowOn(ui))?.text).toBe('Reading your request')
  await ui.unmount()
})

test('bug 2: work done before any step starts comes ahead of the planned steps', async ($, on) => {
  mock.clock(on)
  engine(on)
  await plan($, 'completed', 'pending', 'pending')
  await readFile($, '/work/a.ts')
  const ui = await mounted($, 'terminal')
  expect(await stepsShown(ui)).toEqual(['✓ Step A', '▶ Reading: request', '○ Step B', '○ Step C'])
  await plan($, 'completed', 'in_progress', 'pending')
  expect(await stepsShown(ui)).toEqual(['✓ Step A', '✓ Reading: request', '▶ Step B', '○ Step C'])
  await ui.unmount()
})

test('bug 3: what was learned for one request does not show for the next', async ($, on) => {
  mock.clock(on)
  engine(on)
  await prompt($, 'Make the login test pass today')
  await plan($, 'in_progress')
  await say($, 'The cookie expires far too early.')
  const ui = await mounted($, 'terminal')
  expect(await learnedShown(ui)).toContain('Learned: The cookie expires far too early.')
  await plan($, 'completed')
  await prompt($, 'Write the release notes for Friday')
  expect(await words(ui)).not.toContain('cookie')
  expect(await learnedShown(ui)).not.toContain('cookie')
  await ui.unmount()
})

test('bug 4: two helpers started together are two beads, each with its own calls', async ($, on) => {
  const clock = mock.clock(on)
  const settle: (() => void)[] = []
  on('tool.call', { tool: 'Agent' }, () => new Promise(resolve => settle.push(() => resolve({ result: {}, text: 'reported' } as never))) as never)
  engine(on)
  on('agent.spawn', (_, e) => ({ model: 'haiku', agentId: `agent-of-${e.tool_use_id}` }))
  await plan($, 'in_progress')
  const running = ['one', 'two'].map(id => call($, { tool: 'Agent', tool_use_id: id, description: `Survey ${id}`, prompt: 'x' }))
  await clock.settle()
  for (const id of ['one', 'two']) await call($, { tool: 'Read', file_path: '/work/a.ts', agentId: `agent-of-${id}` })
  for (const id of ['one', 'two']) await $.agent.spawn({ tool_use_id: id, prompt: 'x', description: `Survey ${id}`, subagentType: 'Explore' } as never)
  await call($, { tool: 'Read', file_path: '/work/b.ts', agentId: 'agent-of-two' })
  const ui = await mounted($)
  await ui.press({ key: 'move:0' })
  expect((await ui.findAll({ type: 'Svg' })).map(picture => String(picture.props['source'])).join('').match(/<g class="live"/g)).toHaveLength(2)
  expect(await labels(ui, 'bead:')).toEqual(['⑂ Helper: Survey one running', '⑂ Helper: Survey two running'])
  settle.forEach(finish => finish())
  await Promise.all(running)
  expect(await labels(ui, 'bead:')).toEqual(['⑂ Helper: Survey one', '⑂ Helper: Survey two'])
  await ui.unmount()
})

test('bug 5: a turn that ends on a question in plain text needs the person', async ($, on) => {
  mock.clock(on)
  engine(on)
  await plan($, 'completed')
  await endTurn($, 'Both versions work.\n\nShould I ship the smaller one to everyone today?')
  const ui = await mounted($, 'desktop', false)
  expect(await words(ui)).toContain('Needs you Should I ship the smaller one…')
  expect((await ui.find({ key: 'needs' }))?.type).toBe('Button')
  await ui.press({ key: 'needs' })
  expect(await words(ui)).toContain('Should I ship the smaller one to everyone today?')
  await startTurn($)
  await endTurn($, 'It is live for everyone.')
  expect(await words(ui)).toContain('Done 1 of 1 steps')
  await ui.unmount()
})

test('bug 6: one task at a time shows as under way', async ($, on) => {
  mock.clock(on)
  let made = 0
  on('tool.call', { tool: 'TaskCreate' }, (_, e) => ({ result: { task: { id: String((made += 1)), subject: (e as { subject?: string }).subject } } }) as never)
  engine(on)
  for (const subject of ['Build it', 'Test it']) await call($, { tool: 'TaskCreate', subject, description: '' })
  const ui = await mounted($, 'terminal')
  await task($, '1', 'in_progress')
  await task($, '2', 'in_progress')
  expect(await stepsShown(ui)).toEqual(['○ Build it', '▶ Test it'])
  await task($, '2', 'completed')
  expect(await stepsShown(ui)).toEqual(['▶ Build it', '✓ Test it'])
  await ui.unmount()
})

test('a pending question or a permission prompt needs the person until it is answered', async ($, on) => {
  mock.clock(on)
  let answer: (reply: Reply) => void = () => undefined
  on('tool.call', { tool: 'AskUserQuestion' }, () => new Promise(resolve => (answer = resolve as never)) as never)
  engine(on)
  await plan($, 'in_progress')
  const ui = await mounted($)
  const asked = call($, { tool: 'AskUserQuestion', questions: [{ question: 'Ship it today?' }] })
  while (!(await words(ui)).includes('Needs you Ship it today?')) await ui.redraw()
  answer({ result: {} })
  await asked
  expect(await words(ui)).not.toContain('Needs you')
  await $.session.state({ status: 'waiting', waitingFor: 'permission prompt' })
  expect(await words(ui)).toContain('Needs you Permission needed')
  await $.session.state({ status: 'busy' })
  expect(await words(ui)).not.toContain('Needs you')
  await ui.unmount()
})

test('the same command failing again counts as stuck despite edits between, and Stuck opens the failing command', async ($, on) => {
  mock.clock(on)
  engine(on, { check: { result: {}, text: `Exit code 2\nTraceback (most recent call last):\n${'  at line\n'.repeat(9)}OSError: port 3000 is taken`, isError: true } })
  await plan($, 'in_progress')
  const ui = await mounted($)
  await bash($, 'check', 'Check the port')
  await call($, { tool: 'Edit', file_path: '/work/a.ts' })
  expect(await words(ui)).not.toContain('Stuck')
  await bash($, 'check', 'Check the port')
  await call($, { tool: 'Edit', file_path: '/work/a.ts' })
  expect(await words(ui)).toContain('Stuck')
  await ui.press({ key: 'stuck' })
  expect(await words(ui)).toContain('Check the port failed')
  await bash($, 'other')
  expect(await words(ui)).not.toContain('Stuck')
  await ui.unmount()
})

const strip = {
  name: 'session-strip',
  register(on: On) {
    on('ui.render', { component: 'AbovePrompt' }, ($, e) => {
      const { Text } = $.ui.resolve(e)
      return <Text>the strip</Text>
    })
  },
}

test('the sibling strip hides while the map draws and returns when the agent is idle', { plugins: [strip] }, async ($, on) => {
  mock.clock(on)
  engine(on)
  on('ui.render', { component: 'AbovePromptList' }, ($, e) => {
    const { Box, Text } = $.ui.resolve(e)
    return <Box>{e.props.rows.map(row => <Text>{`row ${row.plugin}`}</Text>)}</Box>
  })
  const rows = ['session-strip', 'agent-map', 'other'].map(plugin => ({ plugin, tree: { type: 'Text' as const, children: [plugin] } }))
  const list = (isWorking: boolean, drawn = rows) => ({ plugin: 'agent-map', component: 'AbovePromptList', surface: 'desktop', props: { ...BAND_PROPS, isWorking, rows: drawn } }) as const
  const shown = async (isWorking: boolean, drawn = rows): Promise<string[]> => {
    const ui = await $.ui.mount(list(isWorking, drawn))
    const names = (await ui.findAll({ type: 'Text' })).map(row => row.text)
    await ui.unmount()
    return names
  }
  expect(await shown(true)).toEqual(['row session-strip', 'row agent-map', 'row other'])
  await plan($, 'in_progress')
  expect(await shown(true)).toEqual(['row agent-map', 'row other'])
  expect(await shown(true, rows.slice(0, 1))).toEqual(['row session-strip'])
  expect(await shown(false)).toEqual(['row session-strip', 'row agent-map', 'row other'])
})

test('an idle map keeps its moves, so a step opens without another button', async ($, on) => {
  mock.clock(on)
  engine(on)
  await plan($, 'completed', 'in_progress')
  await endTurn($)
  const ui = await mounted($, 'desktop', false)
  expect(await words(ui)).toBe('Paused 1 of 2 steps left ✓ Step A ○ Step B')
  expect(await ui.find({ type: 'Svg' })).toBeUndefined()
  await plan($, 'completed', 'completed')
  expect(await words(ui)).toBe('Done 2 of 2 steps ✓ Step A ✓ Step B')
  expect(await stepsShown(ui)).toHaveLength(2)
  await ui.unmount()
})

test('secrets never reach the screen, the kept state or the model', async ($, on) => {
  const clock = mock.clock(on)
  const kept: string[] = []
  const sent: string[] = []
  on('state.set', (_, e, next) => {
    kept.push(JSON.stringify(e))
    return next(e)
  })
  on('model.complete', (_, e) => {
    sent.push(JSON.stringify(e))
    return answered({ ...LABELS, now: `Using ${FAKE_TOKEN}`, learned: `The key is ${FAKE_TOKEN}` })
  })
  engine(on, { 'cat .env': { result: {}, text: 'DB_HOST=hunter2-host' }, login: { result: {}, text: `{"password": "hunter2"}\ntoken ${FAKE_TOKEN}` } })
  await prompt($, `Use ${FAKE_TOKEN} to log in please`)
  await say($, `The login works with ${FAKE_TOKEN} now. Let me use ${FAKE_TOKEN} again.`)
  for (const command of ['cat .env', 'login', `curl -H "Authorization: Bearer ${FAKE_TOKEN}" https://a.test`, 'deploy --password hunter2', 'API_KEY=hunter2 run', 'last']) await bash($, command)
  await clock.advance(1_500)
  await clock.settle()
  await endTurn($, `The password is hunter2 and the token is ${FAKE_TOKEN}. Shall I keep ${FAKE_TOKEN}?`)
  const ui = await mounted($)
  const drawn = JSON.stringify(await ui.drawn())
  expect(kept.length).toBeGreaterThan(0)
  expect(sent).toHaveLength(1)
  for (const written of [...kept, ...sent, drawn]) {
    expect(written).not.toContain('hunter2')
    expect(written).not.toContain(FAKE_TOKEN)
  }
  await ui.unmount()
})

test('the small model writes the big picture for a request, a plan and a finished step, clipped to the word limits', async ($, on) => {
  const clock = mock.clock(on)
  const sent: string[] = []
  let labelled: Record<string, unknown> = { ...LABELS, adds: 'A shop page that opens much faster for everyone', moves: [{ label: 'See why', steps: [] }, { label: 'Speed it up', steps: [] }, { label: 'Try it out', steps: [] }] }
  on('model.complete', (_, e) => {
    sent.push(String((e as { prompt?: unknown }).prompt))
    return answered(labelled)
  })
  engine(on)
  await prompt($, 'I think the shop page has become very slow so please look into it')
  const ui = await mounted($, 'terminal')
  await clock.advance(1_500)
  await clock.settle()
  expect(sent).toHaveLength(1)
  expect(await words(ui)).toContain('⚑ Shop page that opens much faster')
  expect(await labels(ui, 'move:')).toEqual(['▶ See why', '○ Speed it up', '○ Try it out'])

  labelled = { ...LABELS, moves: [{ label: 'Learn all of the rules', steps: [1] }, { label: 'Speed up src/shop.ts', steps: [2] }], steps: [{ number: 1, label: 'Read all of the rules' }, { number: 2, label: 'Speed up' }] }
  await listed($, ['Go through project guidance', 'in_progress'], ['Optimise rendering', 'pending'])
  await clock.advance(10_000)
  await clock.settle()
  expect(sent).toHaveLength(2)
  expect(sent[1]).toContain('Steps to label: 1, 2')
  expect((await nowOn(ui))?.text).toBe('Fixing sign in page')
  expect(await labels(ui, 'move:')).toEqual(['▶ Learn all', '○ Speed up'])

  labelled = { ...LABELS, learned: 'Two rules limit the page size' }
  await listed($, ['Go through project guidance', 'completed'], ['Optimise rendering', 'in_progress'])
  await clock.advance(5_000)
  await clock.settle()
  expect(sent).toHaveLength(2)
  await clock.advance(5_000)
  await clock.settle()
  expect(sent).toHaveLength(3)
  expect(sent[2]).toContain('Just finished: Go through project guidance')
  await ui.press({ key: 'move:0' })
  expect(await labels(ui, 'step:')).toEqual(['✓ Read all'])
  await press(ui, 'step:')
  expect(await words(ui)).toContain('Learned: Two rules limit the page size')
  await ui.unmount()
})

test('between milestones the model is asked at most once a minute, less after a miss, and a failing model leaves the map working', async ($, on) => {
  const clock = mock.clock(on)
  let reply: () => unknown = () => answered(LABELS)
  let asks = 0
  on('model.complete', () => {
    asks += 1
    return reply() as never
  })
  engine(on)
  const work = async (count: number) => {
    for (let index = 0; index < count; index += 1) await readFile($, `/work/${index}.ts`)
    await clock.settle()
  }
  const ui = await mounted($, 'terminal')
  await work(4)
  expect(asks).toBe(0)
  expect(await stepsShown(ui)).toEqual(['▶ Reading: request'])
  await work(1)
  expect(asks).toBe(1)
  expect(await stepsShown(ui)).toEqual(['▶ Fix sign in'])
  await work(12)
  expect(asks).toBe(1)
  reply = () => {
    throw new Error('the model is away')
  }
  await clock.advance(60_000)
  await clock.settle()
  expect(asks).toBe(2)
  expect(await stepsShown(ui)).toEqual(['▶ Fix sign in'])
  reply = () => answered({ ...LABELS, group: 'Test sign in', isNewGroup: true, learned: '' })
  await work(6)
  await clock.advance(60_000)
  await clock.settle()
  expect(asks).toBe(2)
  await clock.advance(60_000)
  await clock.settle()
  expect(asks).toBe(3)
  expect(await stepsShown(ui)).toEqual(['✓ Fix sign in', '▶ Test sign in'])
  await ui.unmount()
})

test('labels that arrive after a new request are dropped', async ($, on) => {
  const clock = mock.clock(on)
  let reply: (labelled: unknown) => void = () => undefined
  on('model.complete', () => new Promise(resolve => (reply = resolve)) as never)
  engine(on)
  await prompt($, 'Make the login test pass today')
  await plan($, 'completed')
  await clock.advance(1_500)
  await clock.settle()
  await prompt($, 'Write the release notes for Friday')
  reply(answered(LABELS))
  await clock.settle()
  const ui = await mounted($)
  expect(await words(ui)).not.toContain('Sign in that lasts')
  await ui.unmount()
})

test('a helper left in the background is one bead until its report arrives', async ($, on) => {
  mock.clock(on)
  engine(on, { Agent: { result: { status: 'async_launched', agentId: 'h1' }, text: 'started' } })
  await plan($, 'in_progress')
  await call($, { tool: 'Agent', description: 'Map the parser', prompt: 'x' })
  for (let index = 0; index < 9; index += 1) await call($, { tool: 'Read', file_path: `/work/${index}.ts`, agentId: 'h1' })
  await call($, { tool: 'TodoWrite', todos: [{ content: 'Helper list', status: 'in_progress' }], agentId: 'h1' })
  const ui = await mounted($)
  await ui.press({ key: 'move:0' })
  expect((await ui.find({ type: 'Svg' }))?.props['alt']).toBe('⑂ Helper: Map the parser running')
  expect(await words(ui)).not.toContain('Helper list')
  await press(ui, 'bead:')
  await endTurn($, 'The parser has two entry points.', 'h1')
  expect(await words(ui)).not.toContain('two entry points')
  expect(await labels(ui, 'bead:')).toEqual(['⑂ Helper: Map the parser'])
  await ui.unmount()
})

test('an opened move with many steps folds the older ones into one mark each, and a mark opens its step', async ($, on) => {
  mock.clock(on)
  engine(on)
  await listed($, ...Array.from({ length: 24 }, (_, index): [string, string] => [`Task ${'ABCDEFGHIJKLMNOPQRSTUVWX'[index]}`, index < 6 ? 'completed' : index === 6 ? 'in_progress' : 'pending']))
  const ui = await mounted($, 'terminal')
  await ui.press({ key: 'move:0' })
  expect(await words(ui)).toContain('2 earlier ✓ ✓ ✓ Task C ✓ Task D ✓ Task E ✓ Task F ▶ Task G ○ Task H')
  expect(await words(ui)).not.toContain('Task A')
  expect(await buttons(ui, 'fold:')).toHaveLength(2)
  await press(ui, 'fold:', 0)
  expect(await words(ui)).toContain('✓ Task A')
  expect(await words(ui)).not.toContain('Task B')
  await press(ui, 'fold:', 0)
  expect(await words(ui)).not.toContain('Task A')
  await ui.unmount()
})

test('the desktop plan tool moves steps by place, and old work stays on the route when the plan is replaced', async ($, on) => {
  mock.clock(on)
  engine(on)
  const change = (input: Record<string, unknown>) => call($, { tool: 'mcp__ccd_turn__update_plan', ...input })
  await change({ items: [{ content: 'Build it', status: 'in_progress' }, { content: 'Test it', status: 'pending' }] })
  await bash($, 'make')
  await change({ advance: true })
  const ui = await mounted($, 'terminal')
  expect(await stepsShown(ui)).toEqual(['✓ Build it', '▶ Test it'])
  await change({ items: [{ content: 'Write the notes', status: 'in_progress' }] })
  expect(await stepsShown(ui)).toEqual(['✓ Build it', '▶ Write notes'])
  await ui.unmount()
})

test('the bar over a move has one segment for each of its steps, each with its own state', async ($, on) => {
  const clock = mock.clock(on)
  on('model.complete', () => answered({ ...LABELS, moves: [{ label: 'Build the report', steps: [1, 2, 3] }, { label: 'Share it', steps: [4] }] }))
  engine(on)
  await plan($, 'completed', 'in_progress', 'pending', 'pending')
  await readFile($, '/work/a.ts')
  await clock.advance(1_500)
  await clock.settle()
  const ui = await mounted($)
  const bars = async (key: string): Promise<unknown[]> => {
    const found: unknown[] = []
    const walk = (node: Drawn): void => {
      if (node.type === 'Box' && node.props?.['height'] === 0.3) found.push(node.props['backgroundColor'])
      for (const child of [node.children, node.props?.['children']].flat(3)) if (child && typeof child === 'object') walk(child as Drawn)
    }
    walk((await ui.find({ key })) as unknown as Drawn)
    return [...found]
  }
  expect(await bars('move:0')).toEqual(['#2fa57a', 'text', '#80808055'])
  expect(await bars('move:1')).toEqual(['#80808055'])
  await ui.unmount()
})

test('a pressed action shows its plain label and whether it failed, and nothing it ran or said', async ($, on) => {
  const kept: string[] = []
  const sent: string[] = []
  on('state.set', (_, e, next) => {
    kept.push(JSON.stringify(e))
    return next(e)
  })
  on('model.complete', (_, e) => {
    sent.push(JSON.stringify(e))
    return answered(LABELS)
  })
  const clock = mock.clock(on)
  engine(on, {
    'cat plaincanarycommand': { result: {}, text: 'plaincanaryoutput', isError: true },
    Grep: { result: {}, text: 'plaincanarymatch' },
    Agent: { result: {}, text: 'plaincanaryanswer' },
  })
  await plan($, 'in_progress')
  await call($, { tool: 'Bash', command: 'cat plaincanarycommand' })
  await call($, { tool: 'Grep', pattern: 'plaincanarypattern' })
  await call($, { tool: 'Agent', description: 'Survey', prompt: 'plaincanaryprompt' })
  await endTurn($, 'plaincanaryreport', 'h1')
  await clock.advance(1_500)
  await clock.settle()
  const ui = await mounted($, 'terminal')
  await ui.press({ key: 'move:0' })
  await press(ui, 'bead:', 0)
  expect(await words(ui)).toContain('Run a command failed')
  expect(sent.length).toBeGreaterThan(0)
  for (const written of [...kept, ...sent, JSON.stringify(await ui.drawn())]) expect(written).not.toContain('plaincanary')
  await ui.unmount()
})

test('a long run of one kind shows its count, which opens every action in it', async ($, on) => {
  mock.clock(on)
  engine(on)
  await plan($, 'in_progress')
  for (let index = 0; index < 30; index += 1) await readFile($, `/work/${index}.ts`)
  await call($, { tool: 'Edit', file_path: '/work/a.ts' })
  for (const surface of SURFACES) {
    const ui = await mounted($, surface)
    await ui.press({ key: 'move:0' })
    const reads = async () => (await labels(ui, 'bead:')).filter(label => label.startsWith('⌕'))
    expect(await labels(ui, 'run:')).toEqual(['⌕ looked'])
    expect(await reads()).toHaveLength(0)
    await press(ui, 'run:')
    while ((await buttons(ui, 'earlier:')).length > 0) await press(ui, 'earlier:')
    expect(await reads()).toHaveLength(30)
    await press(ui, 'bead:', 3)
    expect(await words(ui)).toContain('Read 3.ts')
    await press(ui, 'bead:', 3)
    expect(await reads()).toHaveLength(30)
    await press(ui, 'run:')
    expect(await reads()).toHaveLength(0)
    await ui.press({ key: 'move:0' })
    await ui.unmount()
  }
})

test('speaker names are dropped, the flag never shows a status sentence, and no action is counted', async ($, on) => {
  const clock = mock.clock(on)
  on('model.complete', () => answered({ ...LABELS, adds: 'I am waiting', moves: [], now: 'Worker: saving the map' }))
  engine(on)
  await prompt($, 'I am waiting on the map to be saved today')
  await listed($, ['Me: save the map', 'in_progress'], ['You: remove the counts', 'pending'])
  for (let index = 0; index < 8; index += 1) await readFile($, `/work/${index}.ts`)
  await clock.advance(1_500)
  await clock.settle()
  for (const surface of SURFACES) {
    const ui = await mounted($, surface)
    const closed = await words(ui)
    expect(closed).toContain('Saving map')
    expect(closed).not.toMatch(/\b(?:Me|You|Worker):|⚑|waiting/i)
    await ui.press({ key: 'move:0' })
    const names = (await ui.findAll({ type: 'Button' })).map(button => String(button.props['label']))
    expect(names.join(' ')).not.toMatch(/\d|\b(?:Me|You|Worker):/)
    expect(await words(ui)).not.toMatch(/\d|\b(?:Me|You|Worker):/)
    await ui.press({ key: 'move:0' })
    await ui.unmount()
  }
})

test('one call with several helpers running says helpers, not one helper', async ($, on) => {
  mock.clock(on)
  engine(on, { Workflow: { result: { status: 'async_launched', agentId: 'h1' }, text: 'started' } })
  on('agent.spawn', (_, e) => ({ model: 'm', agentId: `agent-of-${e.description}` }))
  await plan($, 'in_progress')
  await call($, { tool: 'Workflow', tool_use_id: 'w', description: 'Survey' })
  await $.agent.spawn({ tool_use_id: 'w', prompt: 'x', description: 'two', subagentType: 'Explore' } as never)
  const ui = await mounted($, 'desktop', false)
  expect(await words(ui)).toContain('Waiting on Survey')
  await ui.unmount()
})

test('labels asked for before the session ended do not reach the next session', async ($, on) => {
  const clock = mock.clock(on)
  const replies: ((labelled: unknown) => void)[] = []
  on('model.complete', () => new Promise(resolve => replies.push(resolve)) as never)
  on('session.end', () => ({ sessionId: 's' }) as never)
  engine(on)
  await prompt($, 'Make the login test pass today')
  await plan($, 'completed')
  await clock.advance(1_500)
  await clock.settle()
  await $.session.end({ reason: 'clear' } as never)
  await prompt($, 'Write the release notes for Friday')
  replies[0]!(answered(LABELS))
  await clock.settle()
  const ui = await mounted($)
  expect(await words(ui)).not.toContain('Sign in that lasts')
  await ui.unmount()
})

test('the same failing run counts as stuck although another run passed between', async ($, on) => {
  mock.clock(on)
  engine(on, { 'make check': { result: {}, text: 'no', isError: true } })
  await plan($, 'in_progress')
  for (const command of ['make check', 'make docs', 'make check']) await bash($, command, `Run ${command}`)
  const ui = await mounted($)
  expect(await words(ui)).toContain('Stuck')
  await ui.unmount()
})

test('a labelling call that throws is written to the debug log by name alone', async ($, on) => {
  const clock = mock.clock(on)
  const logged: string[] = []
  on('model.complete', () => {
    throw new TypeError('private words')
  })
  on('ui.log', (_, e) => {
    logged.push(`${e.to} ${e.text}`)
    return { value: undefined } as never
  })
  engine(on)
  await prompt($, 'Make the login test pass today')
  await plan($, 'completed')
  await clock.advance(1_500)
  await clock.settle()
  expect(logged.join('\n')).toContain('debug labels:')
  expect(logged.join('\n')).not.toContain('private words')
})

test('a label that names nothing never shows: the step, the move and the headline say what is worked on', async ($, on) => {
  const clock = mock.clock(on)
  const moves = ['Finding out', 'Making it', 'Checking it works'].map(label => ({ label, steps: [] }))
  on('model.complete', () => answered({ ...LABELS, adds: 'A sign in that lasts', moves, now: 'Checking that it works', group: 'Setup and reading', isNewGroup: true }))
  engine(on)
  await prompt($, 'Make the sign in page remember people for a whole week.')
  await readFile($, '/work/src/session.ts')
  await clock.advance(1_500)
  await clock.settle()
  const ui = await mounted($)
  expect((await nowOn(ui))?.text).toBe('Reading: sign in that lasts')
  expect(await labels(ui, 'move:')).toEqual(['Reading: sign in that lasts', 'Building: sign in that lasts', 'Testing: sign in that lasts'])
  expect(await words(ui)).not.toMatch(/Finding out|Checking|Setup and reading/)
  await ui.unmount()
})

test('chat that is not an instruction is never pasted into the headline or a move', async ($, on) => {
  mock.clock(on)
  engine(on)
  await prompt($, 'i am seeing a weird mod ui now')
  await readFile($, '/work/src/session.ts')
  const ui = await mounted($)
  expect(await words(ui)).not.toMatch(/seeing|weird/i)
  expect((await nowOn(ui))?.text).toBe('Reading your request')
  await ui.unmount()
})

test('a waiting line always names what is waited on', async ($, on) => {
  mock.clock(on)
  engine(on)
  let made = 0
  on('agent.spawn', () => ({ model: 'm', agentId: `helper-${(made += 1)}` }))
  await prompt($, 'rebuild the checkout page for phone shoppers')
  await $.agent.spawn({ tool_use_id: 'none', prompt: 'x', description: '', subagentType: 'Explore' } as never)
  await endTurn($)
  const ui = await mounted($, 'desktop', false)
  expect(await words(ui)).toContain('Waiting on a helper for rebuild checkout page')
  for (const name of ['Survey', 'Measure', 'Publish']) await $.agent.spawn({ tool_use_id: name, prompt: 'x', description: name, subagentType: 'Explore' } as never)
  expect(await words(ui)).toContain('Waiting on Survey, Measure, Publish, 1 more')
  await ui.unmount()
})

test('a wait for the person with nothing running names the request', async ($, on) => {
  mock.clock(on)
  engine(on)
  await prompt($, 'rebuild the checkout page for phone shoppers')
  await $.session.state({ status: 'waiting', waitingFor: 'permission prompt' } as never)
  const ui = await mounted($)
  expect(await words(ui)).toContain('Permission needed: rebuild checkout page')
  await ui.unmount()
})

test('the map still draws when the band is only one column wide', async ($, on) => {
  mock.clock(on)
  engine(on)
  await plan($, 'completed', 'in_progress', 'pending')
  for (const columns of [1, 2, 3]) {
    const ui = await $.ui.mount({ ...band('desktop', true), props: { ...band('desktop', true).props, bodyColumns: columns } } as never)
    expect(await ui.find({ type: 'Text', text: /Step A/ })).toBeDefined()
    await ui.unmount()
  }
})

test('while helpers run the map stands alone and names each one, those it met late included', { plugins: [strip] }, async ($, on) => {
  mock.clock(on)
  engine(on)
  on('classic.Stop', () => ({}) as never)
  on('ui.render', { component: 'AbovePromptList' }, ($, e, next) => {
    if (!e.props.rows.some(row => row.plugin === 'session-strip')) return next(e)
    const { Box, Text } = $.ui.resolve(e)
    return <Box>{e.props.rows.map(row => <Text>{`row ${row.plugin}`}</Text>)}</Box>
  })
  await prompt($, 'Split the branch into small slices.')
  await call($, { tool: 'Bash', command: 'ls', description: 'List files', agentId: 'late-one' })
  await endTurn($)
  await $.classic.Stop({ hook_event_name: 'Stop', background_tasks: [{ id: 'late-one', type: 'subagent', status: 'running', description: 'Split the branch' }] } as never)
  const ui = await mounted($, 'desktop', false)
  expect(await words(ui)).toContain('Waiting on Split the branch')
  expect(await words(ui)).not.toContain('Helper at work')
  await ui.unmount()
  const rows = ['session-strip', 'agent-map'].map(plugin => ({ plugin, tree: { type: 'Text' as const, children: [plugin] } }))
  const list = await $.ui.mount({ plugin: 'agent-map', component: 'AbovePromptList', surface: 'desktop', props: { ...BAND_PROPS, isWorking: false, rows } } as const)
  expect((await list.findAll({ type: 'Text' })).map(row => row.text)).toEqual(['agent-map'])
  await list.unmount()
})

test('a control character in a label does not take the map off the screen', async ($, on) => {
  mock.clock(on)
  engine(on)
  await plan($, 'in_progress')
  await bash($, 'ls', 'List\u0000 the\u001b[31m files')
  const ui = await mounted($, 'terminal')
  await press(ui, 'move:')
  expect(await labels(ui, 'bead:')).toHaveLength(1)
  await ui.unmount()
})

test('a call reported twice is one bead that still presses', async ($, on) => {
  mock.clock(on)
  engine(on)
  await plan($, 'in_progress')
  for (let time = 0; time < 2; time += 1) await call($, { tool: 'Read', file_path: '/work/a.ts', tool_use_id: 'same' })
  const ui = await mounted($, 'terminal')
  await press(ui, 'move:')
  expect(await labels(ui, 'bead:')).toEqual(['⌕ Read a.ts'])
  await press(ui, 'bead:')
  await ui.unmount()
})

test('no move or step is drawn as a bare activity', async ($, on) => {
  mock.clock(on)
  engine(on)
  await prompt($, 'rebuild the checkout page for phone shoppers')
  await readFile($, '/work/a.ts')
  const ui = await mounted($, 'terminal')
  expect((await labels(ui, 'move:')).map(label => label.replace(/^\W+|,.*/g, ''))).toEqual(['Reading: rebuild checkout page', 'Building: rebuild checkout page', 'Testing: rebuild checkout page'])
  expect(await stepsShown(ui)).toEqual(['▶ Reading: rebuild checkout'])
  await ui.unmount()
})

test('state kept by an earlier shape is read as empty, not drawn', async ($, on) => {
  mock.clock(on)
  engine(on)
  on('state.get', (_, e, next) => (e.plugin === 'agent-map' ? ({ value: { steps: 'left by an older copy', view: 'plan' }, version: 1 } as never) : next(e)))
  const ui = await mounted($, 'desktop')
  expect(await buttons(ui, 'move:')).toHaveLength(0)
  expect(await words(ui)).toBe('')
  await ui.unmount()
})
