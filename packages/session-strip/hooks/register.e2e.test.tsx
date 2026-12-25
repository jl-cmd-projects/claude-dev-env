import { expect, test } from 'claude-code/testing'

const band = (surface: 'desktop' | 'terminal' | 'mobile' | 'vscode') =>
  ({
    plugin: 'session-strip',
    component: 'AbovePrompt',
    props: { hasSurvey: false, isCollapsed: false, isWorking: true, maxRows: 20, bodyColumns: 80, scroll: { offset: 0, bodyRows: 20 }, view: {} },
    surface,
  }) as const

test('the desktop task list shows step by step, then the question, on every surface', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('turn.complete', () => ({ text: '' }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.tool.call({ tool: 'mcp__ccd_turn__update_plan', items: [{ content: 'Build it', status: 'in_progress' }, { content: 'Test it', status: 'pending' }] } as never)
  await $.tool.call({ tool: 'mcp__ccd_turn__update_plan', advance: true } as never)
  await $.turn.complete({ answer: 'Done.\nShip it?', reason: 'answer' } as never)
  for (const surface of ['desktop', 'terminal', 'mobile', 'vscode'] as const) {
    const ui = await $.ui.mount(band(surface))
    expect(await ui.find({ type: 'Text', text: /✓ Build it/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /▶ Test it/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /I need you/ })).toBeDefined()
    await ui.unmount()
  }
})

test('the cloud task tools fill the same list', async ($, on) => {
  on('tool.call', () => ({ result: { task: { id: '7', subject: 'Ship it' } } }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.tool.call({ tool: 'TaskCreate', subject: 'Ship it' } as never)
  await $.tool.call({ tool: 'TaskUpdate', taskId: '7', status: 'in_progress' } as never)
  const ui = await $.ui.mount(band('desktop'))
  expect(await ui.find({ type: 'Text', text: /▶ Ship it/ })).toBeDefined()
  await ui.unmount()
})

test('another strip in the same place is still drawn under this one', async ($, on) => {
  on('ui.render', ($, e) => {
    const { Text } = $.ui.resolve(e)

    return <Text>another strip</Text>
  })
  const ui = await $.ui.mount(band('desktop'))
  expect(await ui.find({ type: 'Text', text: /another strip/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /I am working/ })).toBeDefined()
  await ui.unmount()
})

const idle = { ...band('desktop'), props: { ...band('desktop').props, isWorking: false } } as const

test('green shows only once the closing answer is judged finished', async ($, on) => {
  let label = 'left'
  on('model.classify' as never, ((_: unknown, e: { labels: string[] }) => ({ value: e.labels[label === 'done' ? 0 : 1] })) as never)
  on('tool.call', () => ({ result: {} }))
  on('turn.complete', () => ({ text: '' }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.tool.call({ tool: 'mcp__ccd_turn__update_plan', items: [{ content: 'Build it', status: 'completed' }, { content: 'Merge it', status: 'in_progress' }] } as never)
  await $.turn.complete({ answer: 'Nothing is needed from you, but I am not done.', reason: 'answer' } as never)
  const ui = await $.ui.mount(idle)
  expect(await ui.find({ type: 'Text', text: /Not done/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /▶ Merge it/ })).toBeDefined()
  label = 'done'
  await $.turn.complete({ answer: 'Merged.', reason: 'answer' } as never)
  expect(await ui.find({ type: 'Text', text: /Fully done/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /✓ Merge it/ })).toBeDefined()
  await ui.unmount()
})

test('Archive shows only when done, fits the rows and shows what the app answers', async ($, on) => {
  const archive = 'mcp__ccd_session_mgmt__archive_session'
  const calls: string[] = []
  let label = 1
  on('tool.call', (_, e) => {
    calls.push(String(e.tool))
    return { result: {}, text: 'This session is pinned' }
  })
  on('tool.list' as never, (() => ({ value: [{ name: archive }] })) as never)
  on('model.classify' as never, ((_: unknown, e: { labels: string[] }) => ({ value: e.labels[label] })) as never)
  on('turn.complete', () => ({ text: '' }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  const todos = [1, 2, 3, 4, 5, 6].map(n => ({ content: `Step ${n}`, status: 'completed', activeForm: `Step ${n}` }))
  await $.tool.call({ tool: 'TodoWrite', todos } as never)
  await $.turn.complete({ answer: 'The pull request is still open.', reason: 'answer' } as never)
  const ui = await $.ui.mount({ ...idle, props: { ...idle.props, maxRows: 4 } })
  expect(await ui.find({ type: 'Button', key: 'archive' })).toBe(undefined)
  label = 0
  await $.turn.complete({ answer: 'Merged.', reason: 'answer' } as never)
  expect((await ui.findAll({ type: 'Text' })).length).toBe(3)
  await ui.press({ key: 'archive' })
  expect(calls).toContain(archive)
  expect(await ui.find({ type: 'Text', text: /This session is pinned/ })).toBeDefined()
  await ui.unmount()
})

test('a check cut off by a restart does not stay on screen', async ($, on) => {
  on('model.classify' as never, (() => new Promise(() => {})) as never)
  on('turn.complete', () => ({ text: '' }))
  on('session.start', () => ({ cwd: '/work' }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.turn.complete({ answer: 'Merged.', reason: 'answer' } as never)
  const ui = await $.ui.mount(idle)
  expect(await ui.find({ type: 'Text', text: /Checking/ })).toBeDefined()
  await $.session.start({ cwd: '/work', surface: 'terminal', isInteractive: true } as never)
  expect(await ui.find({ type: 'Text', text: /could not tell/ })).toBeDefined()
  await ui.unmount()
})

test('the waiting line names the running work the stop reports', async ($, on) => {
  on('classic.Stop' as never, (() => ({})) as never)
  on('turn.complete', () => ({ text: '' }))
  on('model.classify' as never, ((_: unknown, e: { labels: string[] }) => ({ value: e.labels[0] })) as never)
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.classic.Stop({ background_tasks: [{ id: 'b1', type: 'shell', status: 'running', description: 'Run the tests' }], session_crons: [] } as never)
  const ui = await $.ui.mount(idle)
  expect(await ui.find({ type: 'Text', text: /Waiting on: Run the tests/ })).toBeDefined()
  await ui.unmount()
})

test('a secret in a step and in the closing message reaches neither the strip nor the small model', async ($, on) => {
  const asked: string[] = []
  on('model.classify' as never, ((_: unknown, e: { labels: string[] }) => {
    asked.push(JSON.stringify(e))
    return { value: e.labels[1] }
  }) as never)
  on('tool.call', () => ({ result: {} }))
  on('turn.complete', () => ({ text: '' }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  const step = 'log in with password=Zq7canary'
  await $.tool.call({ tool: 'mcp__ccd_turn__update_plan', items: [{ content: step, status: 'in_progress' }] } as never)
  await $.turn.complete({ answer: `${'a line of work\n'.repeat(900)}I ran ${step}\nThe deploy is still open.`, reason: 'answer' } as never)
  const ui = await $.ui.mount(idle)
  await ui.press({ key: 'move:0' })
  expect((await ui.find({ key: 'step:plan:1' }))?.props.label).toContain('log in with password=[hidden]')
  expect(await ui.find({ type: 'Text', text: /Zq7/ })).toBe(undefined)
  expect(asked.length).toBe(1)
  expect(asked[0]).toContain('The deploy is still open.')
  expect(asked[0]).toContain('[hidden]')
  expect(asked[0]).not.toContain('Zq7')
  await ui.unmount()
})

test('a secret in what the app answers to Archive is hidden', async ($, on) => {
  on('tool.call', () => ({ result: {}, text: 'Refused for token=Zq7canary' }))
  on('tool.list' as never, (() => ({ value: [{ name: 'mcp__ccd_session_mgmt__archive_session' }] })) as never)
  on('model.classify' as never, ((_: unknown, e: { labels: string[] }) => ({ value: e.labels[0] })) as never)
  on('turn.complete', () => ({ text: '' }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.turn.complete({ answer: 'Merged.', reason: 'answer' } as never)
  const ui = await $.ui.mount(idle)
  await $.turn.complete({ answer: 'Merged.', reason: 'answer' } as never)
  expect(await ui.find({ type: 'Button', key: 'archive' })).toBeDefined()
  await ui.press({ key: 'archive' })
  expect(await ui.find({ type: 'Text', text: /Refused for token=\[hidden\]/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /Zq7/ })).toBe(undefined)
  await ui.unmount()
})

test('secrets an earlier version saved are hidden on the row and rewritten at session start', async ($, on) => {
  const stored = new Map<string, { value: unknown; version: number }>()
  on('state.get' as never, ((_: unknown, e: { key: string }) => ({ value: stored.get(e.key) ?? { value: undefined, version: 0 } })) as never)
  on('state.set' as never, ((_: unknown, e: { key: string; value: unknown }) => {
    const version = (stored.get(e.key)?.version ?? 0) + 1
    stored.set(e.key, { value: e.value, version })
    return { value: { isSet: true, version } }
  }) as never)
  on('tool.call', () => ({ result: {} }))
  on('session.start', () => ({ cwd: '/work' }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.tool.call({ tool: 'mcp__ccd_turn__update_plan', items: [{ content: 'PLANTED', status: 'in_progress' }] } as never)
  const state = stored.get('state')!
  stored.set('state', { ...state, value: JSON.parse(JSON.stringify(state.value).replace('PLANTED', 'log in with password=Zq7canary')) })
  stored.set('notice', { value: 'Not archived: token=Zq7canary', version: 1 })
  const ui = await $.ui.mount(idle)
  expect(await ui.find({ type: 'Text', text: /log in with password=\[hidden\]/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /Not archived: token=\[hidden\]/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /Zq7/ })).toBe(undefined)
  expect(JSON.stringify([...stored])).toContain('Zq7canary')
  await $.session.start({ cwd: '/work', surface: 'terminal', isInteractive: true } as never)
  expect(JSON.stringify([...stored])).toContain('password=[hidden]')
  expect(JSON.stringify([...stored])).not.toContain('Zq7canary')
  await ui.unmount()
})

const OPEN = 'The deploy is still open.'
const WORK = 'a line of work\n'
const KEY_LINE = 'aB3dE6gH9k'.repeat(6)
const DASHES = '-----'
const pem = (body: string): string => `${DASHES}BEGIN PRIVATE KEY-----\n${body}\n${DASHES}END PRIVATE KEY-----`

const WORDS_CUT = [
  `Fixed the token "refresh" bug. ${OPEN}`,
  `Fixed the token "refresh" bug.\n${OPEN}`,
  `The password is:\n\nZq7canary\n\n${OPEN}`,
  `Cookies:\n- fixed the banner\n\n${OPEN}`,
  `password: Zq7canary. ${OPEN}`,
  `password: Zq7canary\u2014pending`,
  'password: "***"\u2014pending',
  'The password is `***`\u2013unmerged',
  'my\u0007passphrase is Zq7canary deploy pending',
  'password\uff1apending\nStatus: pending',
  "Ran tool x'-p'. The deploy is pending for the users' group.",
  `token: "refresh" bug, "deploy" pending`,
  'The token is not refreshed yet.',
  'Tests pass: 3 of 131.',
  'Tests pass: 131 of 131. \u5c1a\u672a\u5408\u5e76\u3002',
  'Tests pass: 52 unit, 41 live. \u041d\u0435 \u0441\u043b\u0438\u0442\u043e.',
  'Tests pass: 52 unit, 41 live \u274c',
  `The passphrase is rotated deploy pending`,
  `Authorization: Basic Zq7canary, deploy pending`,
  'password: \u4fee\u6b63\u3057\u307e\u3057\u305f\u3002\u307e\u3060\u3067\u3059\u3002',
  `password: Zq7canary\u0000 pending`,
  `${WORK.repeat(900)}password: Zq7canary. ${OPEN}\nThat is all.`,
  `${WORK.repeat(1200)}password: Zq7canary. ${OPEN}\nThat is all.`,
  `${DASHES}BEGIN PRIVATE KEY-----\nZq7canary\n${OPEN}`,
  pem(OPEN),
  `<token>${OPEN}</token>`,
  'rotateToken("Zq7canary", "deploy pending")',
  `password\uff1aZq7canary. ${OPEN}`,
  'I ran setPassword("Zq7canary first. The deploy is still pending on "staging".',
  `password\uff1dZq7canary\u2014pending`,
  `password\uff1aZq7canary\u0000 pending`,
  `The password is\uff1a\n\nZq7canary\n\n${OPEN}`,
]
const ONLY_THE_VALUE_CUT = [
  'The new password is "Zq7canary".',
  'The new password is `Zq7canary`.',
  'The new password is:\n\nZq7canary\n',
  'All merged. password: "Zq7 canary"',
  'All merged. password\uff1a "Zq7 canary".',
  'All merged. password\uff1dZq7canary',
  "Renamed getToken(the user's id) to getId. All merged.",
  'I ran tool "-p"Zq7canary first.\nAll merged.',
  'All merged.\npassword:\n```\nZq7canary\n```',
  'I ran fetch -u "admin:Zq7 canary" https://a.test\nAll merged.',
  'I sent Authorization: Bearer Zq7canary\nAll merged.',
  'I ran SetPassword("Zq7canary") and tool -pZq7canary\nAll merged.',
  `I made this key:\n${pem(`Proc-Type: 4,ENCRYPTED\n\n${KEY_LINE}\n${KEY_LINE}`)}\nAll merged.`,
  `password: see the notes, then go\n${WORK.repeat(900)}All merged.`,
  `${WORK.repeat(1200)}I ran log in with password=Zq7canary\nAll merged.`,
]

for (const [label, answers, shown] of [['finished', WORDS_CUT, /could not tell/], ['left', WORDS_CUT, /Not done/], ['finished', ONLY_THE_VALUE_CUT, /Fully done/]] as const)
  for (const answer of answers)
    test(`judged ${label} reads ${shown.source}: ${JSON.stringify(answer.slice(0, 40))} to ${JSON.stringify(answer.slice(-40))}`, async ($, on) => {
      const asked: string[] = []
      on('model.classify' as never, ((_: unknown, e: { labels: string[] }) => {
        asked.push(JSON.stringify(e))
        return { value: e.labels[label === 'finished' ? 0 : 1] }
      }) as never)
      on('turn.complete', () => ({ text: '' }))
      on('ui.render', ($, e) => {
        const { Box } = $.ui.resolve(e)

        return <Box />
      })
      const ui = await $.ui.mount(idle)
      await $.turn.complete({ answer, reason: 'answer' } as never)
      expect(await ui.find({ type: 'Text', text: shown })).toBeDefined()
      expect(asked.length).toBe(1)
      expect(asked[0]).not.toContain('Zq7')
      await ui.unmount()
    })

test('an ordinary closing message that mentions a secret can be judged done', async ($, on) => {
  on('model.classify' as never, ((_: unknown, e: { labels: string[] }) => ({ value: e.labels[0] })) as never)
  on('turn.complete', () => ({ text: '' }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  const ui = await $.ui.mount(idle)
  for (const answer of ['Tests pass: 131 of 131.', 'Tests pass: 52 unit, 41 live.\nAll merged.', 'The token is refreshed on every login.','I ran log in with password=Zq7canary\nAll merged.']) {
    await $.turn.complete({ answer: 'Stopped.', reason: 'aborted' } as never)
    expect(await ui.find({ type: 'Text', text: /Fully done/ })).toBe(undefined)
    await $.turn.complete({ answer, reason: 'answer' } as never)
    expect(await ui.find({ type: 'Text', text: /Fully done/ })).toBeDefined()
  }
  await ui.unmount()
})

test('a refused step call leaves the list as it was', async ($, on) => {
  let answer: object = { result: {} }
  on('tool.call', () => answer as never)
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  const todos = [{ content: 'Build it', status: 'in_progress' }, { content: 'Ship it', status: 'pending' }]
  await $.tool.call({ tool: 'TodoWrite', todos } as never)
  for (const refusal of [{ result: {}, isError: true }, { deny: 'not allowed' }, { result: { success: false } }]) {
    answer = refusal
    await $.tool.call({ tool: 'TodoWrite', todos: 'all' } as never)
  }
  const ui = await $.ui.mount(band('desktop'))
  expect(await ui.find({ type: 'Text', text: /▶ Build it/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /○ Ship it/ })).toBeDefined()
  await ui.unmount()
})

test('a press opens a move onto its steps, a second press or Close shuts it, and no word on the row goes', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.tool.call({ tool: 'TodoWrite', todos: [{ content: 'Build it', status: 'in_progress' }, { content: 'Ship it', status: 'pending' }] } as never)
  for (const surface of ['desktop', 'terminal', 'mobile', 'vscode'] as const) {
    const ui = await $.ui.mount(band(surface))
    expect(await ui.find({ type: 'Button', key: 'close' })).toBe(undefined)
    await ui.press({ key: 'move:0' })
    expect((await ui.find({ key: 'move:0' }))?.props.label).toBe('Build it ▾')
    expect((await ui.find({ key: 'move:1' }))?.props.label).toBe('Ship it')
    expect((await ui.find({ key: 'step:todo:1' }))?.props.label).toBe('Build it')
    expect(await ui.find({ type: 'Text', text: /I am working/ })).toBeDefined()
    await ui.press({ key: 'move:0' })
    expect(await ui.find({ type: 'Button', key: 'close' })).toBe(undefined)
    await ui.press({ key: 'move:1' })
    expect((await ui.find({ key: 'step:todo:2' }))?.props.label).toBe('Ship it')
    await ui.press({ key: 'close' })
    expect(await ui.find({ key: 'step:todo:2' })).toBe(undefined)
    await ui.unmount()
  }
})

test('before any step an opened move says Nothing yet', async ($, on) => {
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('prompt.submit', async (_, e) => {
    await $.turn.start({ text: e.text, turnId: 't' })
    return { text: e.text }
  })
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.prompt.submit({ text: 'Fix the signup form', wait: false, origin: { kind: 'composer' } } as never)
  const ui = await $.ui.mount(band('desktop'))
  await ui.press({ key: 'move:1' })
  expect(await ui.find({ type: 'Text', text: /^Nothing yet$/ })).toBeDefined()
  await ui.unmount()
})

test('a new request closes the move that was open', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('prompt.submit', async (_, e) => {
    await $.turn.start({ text: e.text, turnId: e.text })
    return { text: e.text }
  })
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.prompt.submit({ text: 'Fix the signup form', wait: false, origin: { kind: 'composer' } } as never)
  await $.tool.call({ tool: 'TodoWrite', todos: [{ content: 'Build it', status: 'in_progress' }] } as never)
  const ui = await $.ui.mount(band('desktop'))
  await ui.press({ key: 'move:0' })
  expect(await ui.find({ type: 'Button', key: 'close' })).toBeDefined()
  await $.prompt.submit({ text: 'Rebuild the checkout page', wait: false, origin: { kind: 'composer' } } as never)
  expect(await ui.find({ type: 'Button', key: 'close' })).toBe(undefined)
  await ui.unmount()
})

const SURFACES = ['desktop', 'terminal', 'mobile', 'vscode'] as const
const command = (description: string) => ({ tool: 'Bash', command: 'ls', description }) as never
const planOf = (...statuses: string[]) => ({ tool: 'TodoWrite', todos: statuses.map((status, index) => ({ content: `Check page ${'abcdefghijklmnopqrstu'[index]}`, status })) }) as never

for (const surface of SURFACES)
  test(`six like dots stack into one tile that opens and folds, and a step title opens its parts on ${surface}`, async ($, on) => {
    on('tool.call', () => ({ result: {} }))
    on('ui.render', ($, e) => {
      const { Box } = $.ui.resolve(e)

      return <Box />
    })
    await $.tool.call(planOf('in_progress'))
    for (let index = 0; index < 6; index += 1) await $.tool.call(command(`Look at page ${index}`))
    const ui = await $.ui.mount(band(surface))
    const dots = async () => (await ui.findAll({ type: 'Button' })).filter(each => String(each.key).startsWith('dot:'))
    await ui.press({ key: 'move:0' })
    expect((await dots()).length).toBe(0)
    const stacked = (await ui.findAll({ type: 'Button' })).find(each => String(each.key).startsWith('run:'))
    expect(stacked?.props.label).toBe('▷…')
    await ui.press({ key: String(stacked?.key) })
    const opened = await dots()
    expect(opened.length).toBe(6)
    await ui.press({ key: String(opened[0]?.key) })
    expect(await ui.find({ type: 'Text', text: /^Look at page 0$/ })).toBeDefined()
    const fold = (await ui.findAll({ type: 'Button' })).find(each => String(each.key).startsWith('fold:'))
    await ui.press({ key: String(fold?.key) })
    expect((await dots()).length).toBe(0)
    expect(await ui.find({ type: 'Text', text: /^Look at page 0$/ })).toBe(undefined)
    await ui.press({ key: 'step:todo:1' })
    expect((await ui.find({ key: 'step:todo:1' }))?.props.label).toBe('Check page a ▾')
    const parts = (await ui.findAll({ type: 'Button' })).filter(each => String(each.key).startsWith('part:'))
    expect(parts.map(each => each.props.label)).toEqual([0, 1, 2, 3, 4, 5].map(index => `Look at page ${index}`))
    await ui.press({ key: 'step:todo:1' })
    expect((await ui.findAll({ type: 'Button' })).some(each => String(each.key).startsWith('part:'))).toBe(false)
    await ui.unmount()
  })

test('Earlier brings back an early failure behind a long run, and the whole run opens', async ($, on) => {
  let isError = false
  on('tool.call', () => ({ result: {}, isError }) as never)
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.tool.call(planOf('in_progress'))
  isError = true
  await $.tool.call(command('Run the first check'))
  isError = false
  for (let index = 0; index < 30; index += 1) await $.tool.call(command(`Look at page ${index}`))
  const ui = await $.ui.mount(band('desktop'))
  const keys = async (prefix: string) => (await ui.findAll({ type: 'Button' })).map(each => String(each.key)).filter(key => key.startsWith(prefix))
  await ui.press({ key: 'move:0' })
  expect((await keys('dot:')).length).toBe(0)
  await ui.press({ key: String((await keys('run:'))[0]) })
  expect((await keys('dot:')).length).toBe(30)
  await ui.press({ key: String((await keys('fold:'))[0]) })
  await ui.press({ key: String((await keys('earlier:'))[0]) })
  expect((await keys('dot:')).length).toBe(1)
  expect((await keys('earlier:')).length).toBe(0)
  await ui.press({ key: String((await keys('run:'))[0]) })
  expect((await keys('dot:')).length).toBe(31)
  await ui.unmount()
})

test('the dots stay bright when the step holding the pressed one is out of view', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  const statuses = (current: number) => Array.from({ length: 21 }, (_, index) => (index < current ? 'completed' : index === current ? 'in_progress' : 'pending'))
  await $.tool.call(planOf(...statuses(0)))
  await $.tool.call(command('Look at the first page'))
  await $.tool.call(planOf(...statuses(6)))
  await $.tool.call(command('Look at the later page'))
  await $.tool.call(planOf(...statuses(0)))
  const ui = await $.ui.mount({ ...band('desktop'), props: { ...band('desktop').props, maxRows: 60 } })
  const dots = async () => (await ui.findAll({ type: 'Button' })).filter(each => String(each.key).startsWith('dot:'))
  await ui.press({ key: 'move:0' })
  await ui.press({ key: String((await dots())[0]?.key) })
  expect((await dots()).map(each => each.props.label)).toEqual(['▷'])
  await $.tool.call(planOf(...statuses(6)))
  expect((await dots()).map(each => each.props.dimColor)).toEqual([false])
  expect(await ui.find({ type: 'Text', text: /^Look at the first page$/ })).toBe(undefined)
  await ui.unmount()
})

test('a drill saved by an earlier version reads as closed below its move', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  on('state.get', ($, e, next) => ((e as { key: string }).key === 'drill' ? ({ value: { value: { moveId: '0', actionId: '', pages: 1 }, version: 1 } } as never) : next(e)))
  await $.tool.call(planOf('in_progress'))
  for (let index = 0; index < 15; index += 1) {
    await $.tool.call(command(`Look at page ${index}`))
    await $.tool.call({ tool: 'Read', file_path: `/work/app/page${index}.ts` } as never)
  }
  const ui = await $.ui.mount(band('desktop'))
  const keys = async () => (await ui.findAll({ type: 'Button' })).map(each => String(each.key).split(':')[0])
  expect(await keys()).toEqual(['move', 'step', 'earlier', ...Array.from({ length: 24 }, () => 'dot'), 'close'])
  await ui.unmount()
})

test('a part with many actions shows the newest six, and Earlier brings back the rest', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.tool.call(planOf('in_progress'))
  for (let index = 0; index < 8; index += 1) await $.tool.call({ tool: 'Read', file_path: `/work/app/page${index}.ts` } as never)
  const ui = await $.ui.mount(band('desktop'))
  const keys = async (prefix: string) => (await ui.findAll({ type: 'Button' })).map(each => String(each.key)).filter(key => key.startsWith(prefix))
  await ui.press({ key: 'move:0' })
  await ui.press({ key: 'step:todo:1' })
  await ui.press({ key: String((await keys('part:'))[0]) })
  expect((await keys('action:')).length).toBe(6)
  await ui.press({ key: String((await keys('earlier:'))[0]) })
  expect((await keys('action:')).length).toBe(8)
  await ui.unmount()
})

test('a step with many commands shows the newest six parts, and Earlier brings back the rest', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.tool.call(planOf('in_progress'))
  for (let index = 0; index < 8; index += 1) await $.tool.call({ tool: 'Bash', command: `ls ${index}`, description: `Look at page ${index}` } as never)
  const ui = await $.ui.mount(band('desktop'))
  const parts = async () => (await ui.findAll({ type: 'Button' })).filter(each => String(each.key).startsWith('part:')).map(each => each.props.label)
  await ui.press({ key: 'move:0' })
  await ui.press({ key: 'step:todo:1' })
  expect(await parts()).toEqual([2, 3, 4, 5, 6, 7].map(index => `Look at page ${index}`))
  await ui.press({ key: 'earlier:parts:todo:1' })
  expect(await parts()).toEqual([0, 1, 2, 3, 4, 5, 6, 7].map(index => `Look at page ${index}`))
  await ui.unmount()
})
