import { expect, mock, test } from 'claude-code/testing'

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
    const ui = await $.ui.mount({ ...band(surface), props: { ...band(surface).props, isWorking: false } })
    expect(await ui.find({ type: 'Text', text: /I need you/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /Build it/ })).toBe(undefined)
    expect((await ui.find({ key: 'move:0' }))?.props.label).toBe('Build it')
    expect((await ui.find({ key: 'move:1' }))?.props.label).toBe('Test it')
    await ui.press({ key: 'move:0' })
    expect((await ui.find({ key: 'step:plan:1' }))?.props.label).toBe('Build it')
    await ui.press({ key: 'move:1' })
    expect((await ui.find({ key: 'step:plan:2' }))?.props.label).toBe('Test it')
    await ui.press({ key: 'close' })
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
  expect(await ui.find({ type: 'Text', text: /▶ Ship it/ })).toBe(undefined)
  expect((await ui.find({ key: 'move:0' }))?.props.label).toBe('Ship it')
  await ui.press({ key: 'move:0' })
  expect((await ui.find({ key: 'step:task:7' }))?.props.label).toBe('Ship it')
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
  expect((await ui.find({ key: 'move:1' }))?.props.label).toBe('Merge it')
  label = 'done'
  await $.turn.complete({ answer: 'Merged.', reason: 'answer' } as never)
  expect(await ui.find({ type: 'Text', text: /Fully done/ })).toBeDefined()
  expect((await ui.find({ key: 'move:1' }))?.props.label).toBe('Merge it')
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
  expect(await ui.find({ type: 'Button', key: 'archive' })).toBeDefined()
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
  expect((await ui.find({ key: 'move:0' }))?.props.label).toBe('Build it')
  expect((await ui.find({ key: 'move:1' }))?.props.label).toBe('Ship it')
  await ui.press({ key: 'move:0' })
  expect((await ui.find({ key: 'step:todo:1' }))?.props.label).toBe('Build it')
  await ui.unmount()
})

test('the now line falls back on conditional steps, strips spelled-out one, and finishes a completed plan', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.prompt.submit({ text: 'Fix the signup form on phones.' } as never)
  await $.turn.start({ turnId: 't1', text: 'Fix the signup form on phones.' } as never)
  const ui = await $.ui.mount(band('desktop'))
  expect(await ui.find({ type: 'Text', text: /Fixing signup form on phones/ })).toBeDefined()
  await $.tool.call({ tool: 'TodoWrite', todos: [{ content: 'Fix the login button if api.test.ts passes', status: 'in_progress', activeForm: 'Fix the login button if api.test.ts passes' }] } as never)
  expect(await ui.find({ type: 'Text', text: /Fixing signup form on phones/ })).toBeDefined()
  await $.tool.call({ tool: 'TodoWrite', todos: [{ content: 'Fix one bug', status: 'in_progress', activeForm: 'Fix one bug' }] } as never)
  expect((await ui.find({ key: 'move:0' }))?.props.label).toBe('Fix bug')
  expect(await ui.find({ type: 'Text', text: /Fixing bug/ })).toBe(undefined)
  await $.tool.call({ tool: 'TodoWrite', todos: [{ content: 'Fix one bug', status: 'completed', activeForm: 'Fix one bug' }] } as never)
  expect(await ui.find({ type: 'Text', text: /Finishing up/ })).toBeDefined()
  await ui.unmount()
})

test('a wrapped question gets enough maxLines at 35 and 45 columns', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('turn.complete', () => ({ text: '' }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  const todos = [1, 2, 3, 4].map(n => ({ content: `Step ${n}`, status: n === 1 ? 'in_progress' : 'pending', activeForm: `Step ${n}` }))
  await $.tool.call({ tool: 'TodoWrite', todos } as never)
  const cases = [
    [35, 'Which configuration authentication architecture middleware?', /Which configuration/],
    [45, 'Should we migrate configuration authentication architecture middleware deployment?', /Should we migrate/],
  ] as const
  for (const [bodyColumns, answer, pattern] of cases) {
    await $.turn.complete({ answer, reason: 'answer' } as never)
    const ui = await $.ui.mount({ ...idle, props: { ...idle.props, maxRows: 5, bodyColumns } })
    const askNode = await ui.find({ type: 'Text', text: pattern })
    expect(askNode).toBeDefined()
    expect(Number(askNode?.props?.maxLines)).toBeGreaterThanOrEqual(3)
    await ui.unmount()
  }
})

test('three moves and the goal draw when rows allow, make way when tight, and drop multi-sentence limits', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  const text = 'Fix the signup form on phones.'
  await $.prompt.submit({ text } as never)
  await $.turn.start({ text, turnId: 't1' } as never)
  const todos = [
    { content: 'Find the bug', status: 'in_progress', activeForm: 'Finding the bug' },
    { content: 'Rebuild the form', status: 'pending', activeForm: 'Rebuilding the form' },
    { content: 'Test on phones', status: 'pending', activeForm: 'Testing on phones' },
    { content: 'Tell the team', status: 'pending', activeForm: 'Telling the team' },
  ]
  await $.tool.call({ tool: 'TodoWrite', todos } as never)
  const wide = await $.ui.mount({ ...idle, props: { ...idle.props, isWorking: true, maxRows: 10, bodyColumns: 120 } })
  expect((await wide.find({ key: 'move:0' }))?.props.label).toBe('Find bug')
  expect((await wide.find({ key: 'move:1' }))?.props.label).toBe('Rebuild form')
  expect((await wide.find({ key: 'move:2' }))?.props.label).toBe('Tell team')
  expect(await wide.find({ type: 'Text', text: /⚑ Fix the signup form on phones/ })).toBeDefined()
  await wide.unmount()
  const tight = await $.ui.mount({ ...idle, props: { ...idle.props, isWorking: true, maxRows: 2, bodyColumns: 120 } })
  expect(await tight.find({ type: 'Text', text: /⚑ Fix the signup form on phones/ })).toBeUndefined()
  expect(await tight.find({ key: 'move:0' })).toBeUndefined()
  expect(await tight.find({ type: 'Text', text: /Finding bug/ })).toBeDefined()
  await tight.unmount()
  const constrained = "Delete all the test users. Don't touch the admin account."
  await $.prompt.submit({ text: constrained } as never)
  await $.turn.start({ text: constrained, turnId: 't2' } as never)
  const limited = await $.ui.mount({ ...idle, props: { ...idle.props, isWorking: true, maxRows: 10, bodyColumns: 120 } })
  expect(await limited.find({ type: 'Text', text: /⚑/ })).toBeUndefined()
  await limited.unmount()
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

test('a long run stacks into one tile that opens its actions, and pressing a step shows its full title, Learned, and parts that open their actions', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.tool.call({ tool: 'TodoWrite', todos: [{ content: 'Inspect the login session expiry', status: 'in_progress' }] } as never)
  for (let index = 0; index < 6; index += 1) await $.tool.call({ tool: 'Read', file_path: `/work/login/page${index}.ts` } as never)
  await $.session.append({ door: 'response', origin: { kind: 'model', model: 'm' }, uuid: 'u1', message: { type: 'assistant', role: 'assistant', content: [{ type: 'text', text: 'The cookie expires far too early.' }] } } as never)
  const ui = await $.ui.mount(band('desktop'))
  const keys = async (prefix: string) => (await ui.findAll({ type: 'Button' })).map(each => String(each.key)).filter(key => key.startsWith(prefix))
  await ui.press({ key: 'move:0' })
  const runKey = (await keys('run:'))[0]
  expect(runKey).toBeDefined()
  expect((await keys('dot:')).length).toBe(0)
  await ui.press({ key: String(runKey) })
  expect((await keys('dot:')).length).toBe(6)
  await ui.press({ key: String((await keys('fold:'))[0]) })
  await ui.press({ key: 'step:todo:1' })
  expect((await ui.find({ key: 'step:todo:1' }))?.props.label).toBe('Inspect the login session expiry ▾')
  expect(await ui.find({ type: 'Text', text: /^Inspect the login session expiry$/ })).toBe(undefined)
  expect(await ui.find({ type: 'Text', text: /^Learned: The cookie expires far too early\.$/ })).toBeDefined()
  const partKey = (await keys('part:'))[0]
  expect(partKey).toBeDefined()
  await ui.press({ key: String(partKey) })
  expect((await keys('action:')).length).toBe(6)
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

test('a tight panel keeps Later reachable and pages through hidden steps', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  const todos = Array.from({ length: 30 }, (_, index) => ({
    content: `Check page ${index + 1}`,
    status: index === 0 ? 'in_progress' : 'pending',
  }))
  await $.tool.call({ tool: 'TodoWrite', todos } as never)
  const ui = await $.ui.mount({ ...band('desktop'), props: { ...band('desktop').props, maxRows: 11, bodyColumns: 140 } })
  await ui.press({ key: 'move:0' })
  expect(await ui.find({ type: 'Button', key: 'later:steps' })).toBeDefined()
  expect(await ui.find({ type: 'Button', key: 'step:todo:10' })).toBe(undefined)
  await ui.press({ key: 'later:steps' })
  if (await ui.find({ type: 'Button', key: 'later:steps' })) await ui.press({ key: 'later:steps' })
  expect(await ui.find({ type: 'Button', key: 'step:todo:10' })).toBeDefined()
  expect(await ui.find({ type: 'Button', key: 'earlier:steps' })).toBeDefined()
  await ui.unmount()
})

test('replacing an open move with a new plan closes its panel', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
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
  await $.tool.call({
    tool: 'TodoWrite',
    todos: [
      { content: 'Find the bug', status: 'in_progress' },
      { content: 'Rebuild the form', status: 'pending' },
      { content: 'Test on phones', status: 'pending' },
      { content: 'Tell the team', status: 'pending' },
    ],
  } as never)
  expect(await ui.find({ type: 'Button', key: 'close' })).toBe(undefined)
  expect((await ui.find({ key: 'move:1' }))?.props.label).toBe('Rebuild form')
  await ui.unmount()
})

test('opening a move shows read, edit and run colored dots and pressing a dot reveals its label', async ($, on) => {
  on('tool.call', (_, e) => (e.tool === 'Bash' ? { result: {}, isError: true } : { result: {} }) as never)
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.tool.call({ tool: 'TodoWrite', todos: [{ content: 'Find the bug', status: 'in_progress' }, { content: 'Rebuild the form', status: 'pending' }] } as never)
  await $.tool.call({ tool: 'Read', tool_use_id: 't-read', file_path: 'form.ts' } as never)
  await $.tool.call({ tool: 'Edit', tool_use_id: 't-edit', file_path: 'form.ts', old_string: 'a', new_string: 'b' } as never)
  await $.tool.call({ tool: 'Bash', tool_use_id: 't-run', command: 'npm test', description: 'Run the tests' } as never)
  const ui = await $.ui.mount(band('desktop'))
  await ui.press({ key: 'move:0' })
  expect((await ui.find({ key: 'dot:t-read' }))?.props.label).toBe('⌕')
  expect((await ui.find({ key: 'dot:t-edit' }))?.props.label).toBe('✎')
  expect((await ui.find({ key: 'dot:t-run' }))?.props.label).toBe('✕')
  await ui.press({ key: 'dot:t-read' })
  expect(await ui.find({ type: 'Text', text: /^Reading$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /I am working/ })).toBeDefined()
  await ui.press({ key: 'dot:t-run' })
  expect(await ui.find({ type: 'Text', text: /^Run the tests failed$/ })).toBeDefined()
  await ui.press({ key: 'dot:t-run' })
  expect(await ui.find({ type: 'Text', text: /^Run the tests failed$/ })).toBe(undefined)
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

test('tight-panel paging with mixed short and wrapped titles never skips a step', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  const longTitle = 'Audit mobile form input validation and verify keyboard focus recovery after errors'
  const todos = [
    { content: 'Step 1', status: 'in_progress' },
    { content: 'Step 2', status: 'pending' },
    { content: 'Step 3', status: 'pending' },
    { content: longTitle, status: 'pending' },
    { content: 'Step 5', status: 'pending' },
    { content: 'Step 6', status: 'pending' },
    ...Array.from({ length: 12 }, (_, index) => ({ content: `Step ${index + 7}`, status: 'pending' })),
  ]
  await $.tool.call({ tool: 'TodoWrite', todos } as never)
  const ui = await $.ui.mount({ ...band('desktop'), props: { ...band('desktop').props, maxRows: 10, bodyColumns: 50 } })
  await ui.press({ key: 'move:0' })
  expect((await ui.find({ key: 'step:todo:1' }))?.props.label).toBe('Step 1')
  expect(await ui.find({ type: 'Button', key: 'later:steps' })).toBeDefined()
  const seen = new Set<string>()
  const names = ['Step 1', 'Step 2', 'Step 3', longTitle, 'Step 5', 'Step 6']
  for (let presses = 0; presses < 6; presses += 1) {
    const buttons = await ui.findAll({ type: 'Button' })
    for (const name of names) {
      if (buttons.some(each => each.props.label === name)) seen.add(name)
    }
    if (!(await ui.find({ type: 'Button', key: 'later:steps' }))) break
    await ui.press({ key: 'later:steps' })
  }
  expect([...seen]).toEqual(names)
  expect(await ui.find({ type: 'Button', key: 'earlier:steps' })).toBeDefined()
  await ui.press({ key: 'earlier:steps' })
  expect(await ui.find({ type: 'Button', key: 'close' })).toBeDefined()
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

test('completing a step in an open plan move keeps the panel open when the move label changes', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.tool.call({
    tool: 'TodoWrite',
    todos: [
      { content: 'Find the bug', status: 'completed' },
      { content: 'Trace the layout', status: 'in_progress' },
      { content: 'Rebuild the form', status: 'pending' },
      { content: 'Ship the fix', status: 'pending' },
    ],
  } as never)
  const ui = await $.ui.mount(band('desktop'))
  await ui.press({ key: 'move:1' })
  expect((await ui.find({ key: 'move:1' }))?.props.label).toBe('Trace layout ▾')
  expect(await ui.find({ type: 'Button', key: 'close' })).toBeDefined()
  await $.tool.call({
    tool: 'TodoWrite',
    todos: [
      { content: 'Find the bug', status: 'completed' },
      { content: 'Trace the layout', status: 'completed' },
      { content: 'Rebuild the form', status: 'in_progress' },
      { content: 'Ship the fix', status: 'pending' },
    ],
  } as never)
  expect((await ui.find({ key: 'move:1' }))?.props.label).toBe('Rebuild form ▾')
  expect(await ui.find({ type: 'Button', key: 'close' })).toBeDefined()
  await ui.unmount()
})

test('pressing I need you shows the whole question and pressing Stuck opens the failing action', async ($, on) => {
  on('tool.call', (_, e) => (e.tool === 'Bash' ? { result: {}, text: 'Exit code 1', isError: true } : { result: {} }) as never)
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('prompt.submit', async (_, e) => {
    await $.turn.start({ text: e.text, turnId: 't2' })
    return { text: e.text }
  })
  on('turn.complete', () => ({ text: '' }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  const longQuestion =
    'Before we ship the updated checkout flow to everyone, should I keep the older summary banner visible for people who still use the saved draft link?'
  await $.turn.complete({ answer: longQuestion, reason: 'answer' } as never)
  const ui = await $.ui.mount(idle)
  expect(await ui.find({ type: 'Button', key: 'needs' })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: new RegExp(longQuestion.replace(/[?]/g, '\\?')) })).toBe(undefined)
  await ui.press({ key: 'needs' })
  expect(await ui.find({ type: 'Text', text: new RegExp(longQuestion.replace(/[?]/g, '\\?')) })).toBeDefined()
  await ui.press({ key: 'needs' })
  expect(await ui.find({ type: 'Text', text: new RegExp(longQuestion.replace(/[?]/g, '\\?')) })).toBe(undefined)
  await ui.unmount()

  await $.prompt.submit({ text: 'Run the suite', wait: false, origin: { kind: 'composer' } } as never)
  await $.tool.call({ tool: 'Bash', tool_use_id: 'f1', command: 'npm test', description: 'Run the tests' } as never)
  await $.tool.call({ tool: 'Bash', tool_use_id: 'f2', command: 'npm test', description: 'Run the tests' } as never)
  const working = await $.ui.mount(band('desktop'))
  expect(await working.find({ type: 'Button', key: 'stuck' })).toBeDefined()
  await working.press({ key: 'stuck' })
  expect(await working.find({ type: 'Text', text: /Run the tests failed/ })).toBeDefined()
  expect(await working.find({ type: 'Button', key: 'close' })).toBeDefined()
  await working.press({ key: 'stuck' })
  expect(await working.find({ type: 'Button', key: 'close' })).toBe(undefined)
  await working.unmount()
})

test("two spawned helpers are both named in Waiting and each keeps its calls under its own action", async ($, on) => {
  on('agent.spawn', (_, e) => ({ model: 'haiku', agentId: `agent-of-${e.tool_use_id}` }) as never)
  on('classic.Stop' as never, (() => ({})) as never)
  on('turn.complete', () => ({ text: '' }))
  on('tool.call', async (_, e) => {
    if (e.tool !== 'Agent') return { result: {} }
    await $.agent.spawn({ tool_use_id: e.tool_use_id, prompt: 'x', description: e.description, subagentType: 'Explore' } as never)
    return { result: { status: 'async_launched', agentId: `agent-of-${e.tool_use_id}` } }
  })
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.tool.call({ tool: 'Read', tool_use_id: 'own', file_path: '/work/own.ts' } as never)
  await $.tool.call({ tool: 'Agent', tool_use_id: 'one', description: 'Trace the triggers', prompt: 'x' } as never)
  await $.tool.call({ tool: 'Agent', tool_use_id: 'two', description: 'Review the design', prompt: 'x' } as never)
  await $.tool.call({ tool: 'Read', tool_use_id: 'r1', file_path: '/work/a.ts', agentId: 'agent-of-one' } as never)
  await $.tool.call({ tool: 'Read', tool_use_id: 'r2', file_path: '/work/b.ts', agentId: 'agent-of-two' } as never)
  await $.tool.call({ tool: 'Read', tool_use_id: 'r3', file_path: '/work/c.ts', agentId: 'agent-of-two' } as never)
  await $.classic.Stop({
    background_tasks: [
      { id: 'agent-of-one', type: 'subagent', status: 'running', description: 'Trace the triggers' },
      { id: 'agent-of-two', type: 'subagent', status: 'running', description: 'Review the design' },
    ],
    session_crons: [],
  } as never)
  await $.turn.complete({ answer: 'Both helpers are away.', reason: 'answer' } as never)
  const ui = await $.ui.mount(idle)
  expect(await ui.find({ type: 'Text', text: /Waiting on: Trace the triggers · Review the design/ })).toBeDefined()
  await ui.press({ key: 'move:0' })
  const dots = (await ui.findAll({ type: 'Button' })).filter(each => String(each.key).startsWith('dot:'))
  expect(dots.length).toBe(3)
  await ui.press({ key: String(dots[1]?.key) })
  expect(await ui.find({ type: 'Text', text: /Helper: Trace the triggers/ })).toBeDefined()
  await ui.press({ key: String(dots[2]?.key) })
  expect(await ui.find({ type: 'Text', text: /Helper: Review the design/ })).toBeDefined()
  await ui.unmount()
})

test('a chat at the 60-question cap makes no more small-model calls and still draws', async ($, on) => {
  const clock = mock.clock(on)
  const stored = new Map<string, unknown>([['asked:chat-capped', 60]])
  let asked = 0
  on('session.id', () => ({ value: 'chat-capped' }) as never)
  on('store.get', (_, e) => ({ value: stored.get(String((e as { key: string }).key)) }) as never)
  on('store.set', (_, e) => {
    const { key, value } = e as { key: string; value: unknown }
    stored.set(String(key), value)
    return { value: undefined } as never
  })
  on('ui.log', () => ({ value: undefined }) as never)
  on('model.complete', () => {
    asked += 1
    return { value: { isAnswered: false, text: '' } } as never
  })
  on('tool.call', () => ({ result: {} }))
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('prompt.submit', async (_, e) => {
    await $.turn.start({ text: e.text, turnId: 't1' })
    return { text: e.text }
  })
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })

  await $.prompt.submit({ text: 'Fix the signup form', wait: false, origin: { kind: 'composer' } } as never)
  await clock.advance(2_000)
  await clock.settle()
  expect(asked).toBe(0)
  const capped = await $.ui.mount(band('desktop'))
  expect(await capped.find({ type: 'Text', text: /I am working/ })).toBeDefined()
  await capped.unmount()
})

test('pressing I need you keeps the question instead of a trailing offer of help', async ($, on) => {
  on('turn.complete', () => ({ text: '' }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.turn.complete({ answer: 'Which color do you want? Is there anything else I can help you with?', reason: 'answer' } as never)
  const ui = await $.ui.mount(idle)
  expect(await ui.find({ type: 'Text', text: /Which color do you want\?/ })).toBeDefined()
  await ui.press({ key: 'needs' })
  expect(await ui.find({ type: 'Text', text: /Which color do you want\?/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /anything else/ })).toBe(undefined)
  await ui.unmount()
})

test('40 long steps at 46 columns fit within maxRows without overflowing', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  const todos = Array.from({ length: 40 }, (_, index) => ({
    content: `Step ${index + 1}: read the notes on how people sign in and check the old form links`,
    status: index === 0 ? 'in_progress' : 'pending',
    activeForm: `Step ${index + 1}`,
  }))
  await $.tool.call({ tool: 'TodoWrite', todos } as never)
  const ui = await $.ui.mount({ ...band('terminal'), props: { ...band('terminal').props, bodyColumns: 46, maxRows: 12 } })
  expect(await ui.find({ type: 'Text', text: /Step 1:/ })).toBe(undefined)
  await ui.press({ key: 'move:0' })
  expect((await ui.find({ key: 'step:todo:1' }))?.props.label).toContain('Step 1:')
  expect(await ui.find({ type: 'Button', key: 'later:steps' })).toBeDefined()
  await ui.unmount()
})

test('every button press keeps status, moves and goal words at 46, 80 and 120 columns on desktop and terminal', async ($, on) => {
  let isError = false
  const archive = 'mcp__ccd_session_mgmt__archive_session'
  on('tool.call', (_, e) => (e.tool === archive ? ({ result: {}, text: 'Pinned' } as never) : ({ result: {}, isError } as never)))
  on('tool.list' as never, (() => ({ value: [{ name: archive }] })) as never)
  on('model.classify' as never, ((_: unknown, e: { labels: string[] }) => ({ value: e.labels[0] })) as never)
  on('turn.complete', () => ({ text: '' }))
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('ui.log' as never, (() => ({ value: undefined })) as never)
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.prompt.submit({ text: 'Fix the signup form on phones.', origin: { kind: 'user' } } as never)
  await $.turn.start({ text: 'Fix the signup form on phones.', turnId: 't1' } as never)
  await $.tool.call({
    tool: 'TodoWrite',
    todos: [
      { content: 'Read the notes on how people sign in and list every page that still links to the old form', status: 'in_progress', activeForm: 'Read notes' },
      { content: 'Rebuild the form', status: 'pending', activeForm: 'Rebuild form' },
      { content: 'Test on phones', status: 'pending', activeForm: 'Test on phones' },
    ],
  } as never)
  for (let index = 0; index < 6; index += 1) await $.tool.call({ tool: 'Read', file_path: `/work/app/page${index}.ts` } as never)
  isError = true
  await $.tool.call({ tool: 'Bash', command: 'npm test', description: 'Run the tests' } as never)
  await $.tool.call({ tool: 'Bash', command: 'npm test', description: 'Run the tests' } as never)
  isError = false

  for (const surface of ['desktop', 'terminal'] as const) {
    for (const bodyColumns of [46, 80, 120]) {
      const ui = await $.ui.mount({ ...band(surface), props: { ...band(surface).props, bodyColumns, maxRows: 30 } })
      const snapshot = async () => {
        const texts = (await ui.findAll({ type: 'Text' })).map(each => String(each.text ?? ''))
        const labels = (await ui.findAll({ type: 'Button' })).map(each => String(each.props.label ?? ''))
        return [...texts, ...labels].join(' ')
      }
      const keepsCore = async () => {
        const words = await snapshot()
        expect(words).toContain('Stuck on: Run the tests')
        expect(words).toContain('Fix the signup form on phones')
        expect(words).toContain('Rebuild form')
      }
      await keepsCore()
      await ui.press({ key: 'stuck' })
      await keepsCore()
      await ui.press({ key: 'stuck' })
      await keepsCore()
      await ui.press({ key: 'move:0' })
      await keepsCore()
      const keys = async (prefix: string) => (await ui.findAll({ type: 'Button' })).map(each => String(each.key)).filter(key => key.startsWith(prefix))
      for (const prefix of ['run:', 'dot:', 'step:', 'part:']) {
        const found = (await keys(prefix))[0]
        if (found) {
          await ui.press({ key: found })
          await keepsCore()
        }
      }
      await ui.press({ key: 'close' })
      await keepsCore()
      await ui.unmount()
    }
  }
})

test('when idle with an in-progress step, the headline reads Not done and no move is marked current', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('turn.complete', () => ({ text: '' }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.tool.call({ tool: 'TodoWrite', todos: [{ content: 'Build it', status: 'in_progress' }, { content: 'Ship it', status: 'pending' }] } as never)
  const working = await $.ui.mount(band('desktop'))
  expect(await working.find({ type: 'Text', text: /^▶$/ })).toBeDefined()
  await working.unmount()

  await $.turn.complete({ answer: 'Still working on it.', reason: 'answer' } as never)
  const stopped = await $.ui.mount(idle)
  expect(await stopped.find({ type: 'Text', text: /Not done/ })).toBeDefined()
  expect(await stopped.find({ type: 'Text', text: /^▶$/ })).toBe(undefined)
  await stopped.unmount()
})

test('pressing a move still opens its steps when status and moves exactly fill maxRows', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.prompt.submit({ text: 'Fix the signup form on phones.', origin: { kind: 'composer' } } as never)
  await $.turn.start({ text: 'Fix the signup form on phones.', turnId: 't1' } as never)
  await $.tool.call({
    tool: 'TodoWrite',
    todos: [
      { content: 'Find the bug', status: 'in_progress' },
      { content: 'Rebuild the form', status: 'pending' },
      { content: 'Tell the team', status: 'pending' },
    ],
  } as never)
  const workingFit = await $.ui.mount({ ...band('desktop'), props: { ...band('desktop').props, maxRows: 4, bodyColumns: 120 } })
  expect((await workingFit.find({ key: 'move:0' }))?.props.label).toBe('Find bug')
  await workingFit.press({ key: 'move:0' })
  expect((await workingFit.find({ key: 'step:todo:1' }))?.props.label).toBe('Find the bug')
  expect(await workingFit.find({ type: 'Button', key: 'close' })).toBeDefined()
  await workingFit.press({ key: 'close' })
  await workingFit.unmount()

  const idleFit = await $.ui.mount({ ...idle, props: { ...idle.props, maxRows: 3, bodyColumns: 120 } })
  expect((await idleFit.find({ key: 'move:0' }))?.props.label).toBe('Find bug')
  await idleFit.press({ key: 'move:0' })
  expect((await idleFit.find({ key: 'step:todo:1' }))?.props.label).toBe('Find the bug')
  expect(await idleFit.find({ type: 'Button', key: 'close' })).toBeDefined()
  await idleFit.press({ key: 'close' })
  await idleFit.unmount()
})

test('a stale open move id at exact-fit height keeps the now line and goal visible', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.prompt.submit({ text: 'Fix the signup form on phones.', origin: { kind: 'composer' } } as never)
  await $.turn.start({ text: 'Fix the signup form on phones.', turnId: 't1' } as never)
  await $.tool.call({
    tool: 'TodoWrite',
    todos: [
      { content: 'Find the bug in the signup form', status: 'in_progress' },
      { content: 'Rebuild the form', status: 'pending' },
      { content: 'Tell the team', status: 'pending' },
    ],
  } as never)
  const ui = await $.ui.mount({ ...band('desktop'), props: { ...band('desktop').props, maxRows: 4, bodyColumns: 120 } })
  await ui.press({ key: 'move:2' })
  expect((await ui.find({ key: 'step:todo:3' }))?.props.label).toBe('Tell the team')
  expect(await ui.find({ type: 'Text', text: /Finding bug in signup form/ })).toBe(undefined)

  await $.tool.call({
    tool: 'TodoWrite',
    todos: [
      { content: 'Find the bug in the signup form', status: 'in_progress' },
      { content: 'Rebuild the form', status: 'pending' },
    ],
  } as never)
  expect(await ui.find({ type: 'Button', key: 'close' })).toBe(undefined)
  expect(await ui.find({ type: 'Text', text: /Finding bug in signup form/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /⚑ Fix the signup form on phones/ })).toBeDefined()
  await ui.unmount()
})

test('opening a step whose title fits in the header omits the duplicate bold title, and omits Learned when it repeats the title', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.tool.call({ tool: 'TodoWrite', todos: [{ content: 'Push everything to branches', status: 'in_progress' }] } as never)
  await $.session.append({ door: 'response', origin: { kind: 'model', model: 'm' }, uuid: 'u-repeat', message: { type: 'assistant', role: 'assistant', content: [{ type: 'text', text: 'Push everything to branches.' }] } } as never)
  const ui = await $.ui.mount(band('desktop'))
  await ui.press({ key: 'move:0' })
  expect(await ui.find({ type: 'Text', text: /^Learned:/ })).toBe(undefined)
  await ui.press({ key: 'step:todo:1' })
  expect((await ui.find({ key: 'step:todo:1' }))?.props.label).toBe('Push everything to branches ▾')
  expect(await ui.find({ type: 'Text', text: /^Push everything to branches$/ })).toBe(undefined)
  expect(await ui.find({ type: 'Text', text: /^Learned:/ })).toBe(undefined)
  expect(await ui.find({ type: 'Text', text: /^Nothing yet$/ })).toBeDefined()
  await ui.unmount()
})

test('a lit action dot does not duplicate the same part or action text when step detail is open, and still shows when detail hides it', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.tool.call({ tool: 'TodoWrite', todos: [{ content: 'Build the page', status: 'in_progress' }] } as never)
  await $.tool.call({ tool: 'Read', tool_use_id: 'r-one', file_path: '/work/app/one.ts' } as never)
  await $.tool.call({ tool: 'Read', tool_use_id: 'r-two', file_path: '/work/app/two.ts' } as never)
  await $.tool.call({ tool: 'Bash', tool_use_id: 'b-one', command: 'true', description: 'Check the page build' } as never)
  const ui = await $.ui.mount(band('desktop'))
  await ui.press({ key: 'move:0' })
  await ui.press({ key: 'dot:b-one' })
  expect(await ui.find({ type: 'Text', text: /^Check the page build$/ })).toBeDefined()
  await ui.press({ key: 'step:todo:1' })
  expect(await ui.find({ type: 'Text', text: /^Check the page build$/ })).toBe(undefined)
  expect((await ui.findAll({ type: 'Button' })).filter(each => each.props.label === 'Check the page build').length).toBe(1)

  await ui.press({ key: 'dot:r-one' })
  expect(await ui.find({ type: 'Text', text: /^Reading$/ })).toBeDefined()
  const readPart = (await ui.findAll({ type: 'Button' })).find(each => String(each.key).startsWith('part:') && String(each.props.label).includes('Read'))
  expect(readPart).toBeDefined()
  await ui.press({ key: String(readPart?.key) })
  expect(await ui.find({ type: 'Text', text: /^Reading$/ })).toBe(undefined)
  expect((await ui.findAll({ type: 'Button' })).filter(each => each.props.label === 'Reading').length).toBe(2)
  await ui.unmount()
})

test('goal is omitted when it matches a move label verbatim', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.prompt.submit({ text: 'Fix signup form' } as never)
  await $.turn.start({ text: 'Fix signup form', turnId: 't-same' } as never)
  await $.tool.call({ tool: 'TodoWrite', todos: [{ content: 'Fix signup form', status: 'in_progress' }] } as never)
  const ui = await $.ui.mount(band('desktop'))
  expect((await ui.find({ key: 'move:0' }))?.props.label).toBe('Fix signup form')
  expect(await ui.find({ type: 'Text', text: /⚑/ })).toBe(undefined)
  await ui.unmount()
})

type DrawnNode = { type?: string; props?: Record<string, unknown>; hover?: Record<string, unknown>; children?: unknown[] }

function hoverTextsFor(root: unknown, anchorKey: string): string[] | undefined {
  const texts = (node: unknown): string[] =>
    typeof node === 'string' ? [node] : Array.isArray(node) ? node.flatMap(texts) : node && typeof node === 'object' ? texts((node as DrawnNode).children ?? []) : []
  const walk = (node: unknown): string[] | undefined => {
    if (Array.isArray(node)) return node.reduce<string[] | undefined>((hit, child) => hit ?? walk(child), undefined)
    if (!node || typeof node !== 'object') return undefined
    const held = node as DrawnNode
    if (held.type === 'Box' && held.props?.['key'] === anchorKey) {
      const card = (held.children ?? []).find(
        (c): c is DrawnNode =>
          !!c && typeof c === 'object' && (c as DrawnNode).type === 'Box' && (c as DrawnNode).props?.['position'] === 'absolute' && (c as DrawnNode).props?.['display'] === 'none' && (c as DrawnNode).hover?.['display'] === 'flex',
      )
      return card ? texts(card.children ?? []) : undefined
    }
    return walk(held.children ?? [])
  }
  return walk(root)
}

test('desktop renders hover summary popups on moves, steps, dots, and stacked runs, and omits them on terminal', async ($, on) => {
  let bashCount = 0
  on('tool.call', (_, e) => (String(e.tool) === 'Bash' && ++bashCount === 1 ? { result: {}, text: 'failed with API_TOKEN=secretHoverCanary99', isError: true } : { result: {} }))
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)
    return <Box />
  })
  await $.prompt.submit({ text: 'Check the build and clean up styles.', origin: { kind: 'composer' } } as never)
  await $.turn.start({ text: 'Check the build and clean up styles.', turnId: 't1' } as never)
  await $.tool.call({
    tool: 'TodoWrite',
    todos: [
      { content: 'Inspect the config', status: 'completed' },
      { content: 'Fix the failing check', status: 'in_progress' },
      { content: 'Polish the layout', status: 'pending' },
    ],
  } as never)
  await $.tool.call({ tool: 'Bash', command: 'npm test', description: 'Run unit tests', tool_use_id: 'call-fail' } as never)
  for (const [i, name] of ['a', 'b', 'c', 'd', 'e', 'f'].entries()) {
    await $.tool.call({ tool: 'Read', file_path: `/work/src/${name}.ts`, tool_use_id: `call-r${i + 1}` } as never)
  }

  const desktop = await $.ui.mount({ ...band('desktop'), props: { ...band('desktop').props, maxRows: 20, bodyColumns: 100 } })
  const closedTree = await desktop.drawn()
  expect(hoverTextsFor(closedTree, 'hover:move:0')).toEqual(['1 done'])
  const activeMoveHover = hoverTextsFor(closedTree, 'hover:move:1')
  expect(activeMoveHover?.[0]).toBe('1 active')
  expect(activeMoveHover?.some(line => line.includes('Failed:'))).toBe(true)
  expect(hoverTextsFor(closedTree, 'hover:move:2')).toEqual(['1 planned'])
  expect(JSON.stringify(closedTree)).not.toContain('secretHoverCanary99')

  await desktop.press({ key: 'move:1' })
  const openTree = await desktop.drawn()
  const stepHover = hoverTextsFor(openTree, 'hover:step:todo:2')
  expect(stepHover?.[0]).toBe('7 actions (1 failed)')
  expect(stepHover?.some(line => line.includes('Failed:'))).toBe(true)
  expect(hoverTextsFor(openTree, 'hover:dot:call-fail')).toEqual(['Run unit tests · Failed', 'failed with API_TOKEN=[hidden]'])
  expect(JSON.stringify(openTree)).not.toContain('secretHoverCanary99')
  expect(hoverTextsFor(openTree, 'hover:run:call-r1')).toEqual(['6 actions (passed)', 'Reading'])
  await desktop.unmount()

  const narrow = await $.ui.mount({ ...band('desktop'), props: { ...band('desktop').props, maxRows: 20, bodyColumns: 60 } })
  expect(hoverTextsFor(await narrow.drawn(), 'hover:move:0')).toEqual(['1 done'])
  await narrow.unmount()

  const terminal = await $.ui.mount({ ...band('terminal'), props: { ...band('terminal').props, maxRows: 20, bodyColumns: 100 } })
  const terminalTree = await terminal.drawn()
  expect(hoverTextsFor(terminalTree, 'hover:move:0')).toBe(undefined)
  expect(hoverTextsFor(terminalTree, 'hover:move:1')).toBe(undefined)
  await terminal.unmount()
})

test('a completed unplanned move whose currentId points to a finished step shows done and learned instead of Now', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)
    return <Box />
  })
  await $.prompt.submit({ text: 'Inspect the config file and update the port.', origin: { kind: 'composer' } } as never)
  await $.turn.start({ text: 'Inspect the config file and update the port.', turnId: 't-done' } as never)
  await $.tool.call({ tool: 'Read', file_path: '/work/config.json', tool_use_id: 'call-read-done' } as never)
  await $.session.append({ door: 'response', origin: { kind: 'model', model: 'm' }, uuid: 'u-done', message: { type: 'assistant', role: 'assistant', content: [{ type: 'text', text: 'The port is set to 8080.' }] } } as never)
  await $.tool.call({ tool: 'Edit', file_path: '/work/config.json', old_string: '8080', new_string: '9090', tool_use_id: 'call-edit-now' } as never)

  const ui = await $.ui.mount({ ...band('desktop'), props: { ...band('desktop').props, maxRows: 20, bodyColumns: 100 } })
  const hover = hoverTextsFor(await ui.drawn(), 'hover:move:0')
  expect(hover).toBeDefined()
  expect(hover?.[0]).toBe('1 done')
  expect(hover?.some(line => line.startsWith('Now:'))).toBe(false)
  expect(hover?.some(line => line.includes('Learned: The port is set to 8080.'))).toBe(true)
  await ui.unmount()
})

test('opening a move previews Learned, unfolding a stack shows its latest action, and switching steps clears stale dot focus', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.tool.call({
    tool: 'TodoWrite',
    todos: [
      { content: 'Inspect the login session expiry', status: 'in_progress' },
      { content: 'Update the cookie lifetime', status: 'pending' },
      { content: 'Rebuild the login form', status: 'pending' },
      { content: 'Test on phones', status: 'pending' },
      { content: 'Verify the checkout page', status: 'pending' },
      { content: 'Publish the release', status: 'pending' },
    ],
  } as never)
  for (let index = 0; index < 6; index += 1) await $.tool.call(command(`Look at page ${index}`))
  await $.session.append({
    door: 'response',
    origin: { kind: 'model', model: 'm' },
    uuid: 'u-learned',
    message: { type: 'assistant', role: 'assistant', content: [{ type: 'text', text: 'The cookie expires far too early.' }] },
  } as never)
  const ui = await $.ui.mount(band('desktop'))
  const keys = async (prefix: string) => (await ui.findAll({ type: 'Button' })).map(each => String(each.key)).filter(key => key.startsWith(prefix))

  await ui.press({ key: 'move:0' })
  expect(await ui.find({ type: 'Text', text: /^Learned: The cookie expires far too early\.$/ })).toBeDefined()

  await ui.press({ key: String((await keys('run:'))[0]) })
  expect((await keys('dot:')).length).toBe(6)
  expect(await ui.find({ type: 'Text', text: /^Look at page 5$/ })).toBeDefined()

  await ui.press({ key: 'step:todo:2' })
  expect(await ui.find({ type: 'Text', text: /^Look at page 5$/ })).toBe(undefined)
  expect((await ui.find({ key: 'step:todo:2' }))?.props.label).toBe('Update the cookie lifetime ▾')
  await ui.unmount()
})

test('pressing Stuck on a long move jumps directly to the failing step outside the default window', async ($, on) => {
  let isError = false
  on('tool.call', () => ({ result: {}, isError }) as never)
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  const statuses = (current: number) => Array.from({ length: 21 }, (_, index) => (index < current ? 'completed' : index === current ? 'in_progress' : 'pending'))
  await $.tool.call(planOf(...statuses(0)))
  isError = true
  await $.tool.call(command('Run the login tests'))
  await $.tool.call(command('Run the login tests'))
  isError = false
  await $.tool.call(planOf(...statuses(6)))
  const ui = await $.ui.mount(band('desktop'))
  expect(await ui.find({ type: 'Button', key: 'stuck' })).toBeDefined()
  await ui.press({ key: 'stuck' })
  expect(await ui.find({ key: 'step:todo:1' })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^Run the login tests failed$/ })).toBeDefined()
  await ui.unmount()
})

test('pressing Stuck keeps the failing step visible when the panel shrinks to three steps', async ($, on) => {
  let isError = false
  on('tool.call', () => ({ result: {}, isError }) as never)
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  const makeTodos = (current: number) =>
    Array.from({ length: 36 }, (_, index) => ({
      content: `Check page ${index + 1}`,
      status: index < current ? 'completed' : index === current ? 'in_progress' : 'pending',
    }))
  await $.tool.call({ tool: 'TodoWrite', todos: makeTodos(9) } as never)
  isError = true
  await $.tool.call(command('Run the login tests'))
  await $.tool.call(command('Run the login tests'))
  isError = false
  await $.tool.call({ tool: 'TodoWrite', todos: makeTodos(0) } as never)
  const ui = await $.ui.mount({ ...band('desktop'), props: { ...band('desktop').props, maxRows: 9, bodyColumns: 120 } })
  await ui.press({ key: 'stuck' })
  const stepKeys = (await ui.findAll({ type: 'Button' })).map(each => String(each.key)).filter(key => key.startsWith('step:'))
  expect(stepKeys.length).toBe(3)
  expect(stepKeys).toContain('step:todo:10')
  await ui.unmount()
})

test('pressing Later from a Stuck-anchored window advances from that window instead of jumping to the active step', async ($, on) => {
  let isError = false
  on('tool.call', () => ({ result: {}, isError }) as never)
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  const makeTodos = (current: number) =>
    Array.from({ length: 63 }, (_, index) => ({
      content: `Check page ${index + 1}`,
      status: index < current ? 'completed' : index === current ? 'in_progress' : 'pending',
    }))
  await $.tool.call({ tool: 'TodoWrite', todos: makeTodos(0) } as never)
  isError = true
  await $.tool.call(command('Run the login tests'))
  await $.tool.call(command('Run the login tests'))
  isError = false
  await $.tool.call({ tool: 'TodoWrite', todos: makeTodos(20) } as never)
  const ui = await $.ui.mount(band('desktop'))
  await ui.press({ key: 'stuck' })
  expect(await ui.find({ key: 'step:todo:1' })).toBeDefined()
  expect(await ui.find({ key: 'later:steps' })).toBeDefined()
  await ui.press({ key: 'later:steps' })
  expect(await ui.find({ key: 'step:todo:7' })).toBeDefined()
  expect(await ui.find({ key: 'step:todo:21' })).toBe(undefined)
  await ui.unmount()
})

test('unfolding a stacked run at exact-fit height yields the action preview so all dots stay expanded', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  await $.tool.call(planOf('in_progress'))
  for (let index = 0; index < 12; index += 1) await $.tool.call(command(`Look at page ${index}`))
  const ui = await $.ui.mount({ ...band('terminal'), props: { ...band('terminal').props, maxRows: 7, bodyColumns: 32 } })
  const keys = async (prefix: string) => (await ui.findAll({ type: 'Button' })).map(each => String(each.key)).filter(key => key.startsWith(prefix))
  await ui.press({ key: 'move:0' })
  expect((await keys('run:')).length).toBe(1)
  await ui.press({ key: String((await keys('run:'))[0]) })
  expect((await keys('dot:')).length).toBe(12)
  expect((await keys('fold:')).length).toBe(1)
  await ui.unmount()
})

test('working state suppresses generic fallback and redundant doing/goal labels while keeping distinct info', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)
    return <Box />
  })

  await $.prompt.submit({ text: 'thanks', origin: { kind: 'composer' } } as never)
  await $.turn.start({ text: 'thanks', turnId: 't-generic' } as never)
  const genericUi = await $.ui.mount(band('desktop'))
  expect(await genericUi.find({ type: 'Text', text: /I am working/ })).toBeDefined()
  expect(await genericUi.find({ type: 'Text', text: /Working on your request/ })).toBe(undefined)
  await genericUi.unmount()

  await $.prompt.submit({ text: 'Ship the checkout page.', origin: { kind: 'composer' } } as never)
  await $.turn.start({ text: 'Ship the checkout page.', turnId: 't-unplanned' } as never)
  const unplannedUi = await $.ui.mount(band('desktop'))
  expect(await unplannedUi.find({ type: 'Text', text: /Shipping checkout page/ })).toBeDefined()
  expect(await unplannedUi.find({ type: 'Text', text: /⚑ Ship the checkout page/ })).toBe(undefined)
  await unplannedUi.unmount()

  await $.tool.call({
    tool: 'TodoWrite',
    todos: [
      { content: 'Read the notes', status: 'completed' },
      { content: 'Build the page', status: 'in_progress' },
      { content: 'Check the page', status: 'pending' },
    ],
  } as never)
  const plannedUi = await $.ui.mount({ ...band('desktop'), props: { ...band('desktop').props, maxRows: 10, bodyColumns: 120 } })
  expect((await plannedUi.find({ key: 'move:1' }))?.props.label).toBe('Build page')
  expect(await plannedUi.find({ type: 'Text', text: /Building page/ })).toBe(undefined)
  expect(await plannedUi.find({ type: 'Text', text: /⚑ Ship the checkout page/ })).toBeDefined()
  await plannedUi.unmount()

  const narrowRowsUi = await $.ui.mount({ ...band('desktop'), props: { ...band('desktop').props, maxRows: 2, bodyColumns: 120 } })
  expect(await narrowRowsUi.find({ key: 'move:1' })).toBe(undefined)
  expect(await narrowRowsUi.find({ type: 'Text', text: /Building page/ })).toBeDefined()
  await narrowRowsUi.unmount()
})

test('hovered and expanded states omit duplicate move, step, and dot popovers and never repeat bold step titles', async ($, on) => {
  let isError = false
  on('tool.call', () => ({ result: {}, isError }) as never)
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)
    return <Box />
  })

  await $.prompt.submit({ text: 'Ship the checkout page.', origin: { kind: 'composer' } } as never)
  await $.turn.start({ text: 'Ship the checkout page.', turnId: 't-hover' } as never)
  await $.tool.call({
    tool: 'TodoWrite',
    todos: [
      { content: 'Read the notes', status: 'completed' },
      { content: 'Build the page', status: 'in_progress' },
      { content: 'Check the page', status: 'pending' },
    ],
  } as never)
  await $.tool.call({ tool: 'Read', tool_use_id: 'd-read', file_path: '/work/notes.txt' } as never)
  await $.tool.call({ tool: 'Bash', tool_use_id: 'd-check', command: 'true', description: 'Check the page build' } as never)
  await $.session.append({
    door: 'response',
    origin: { kind: 'model', model: 'm' },
    uuid: 'u-note',
    message: { type: 'assistant', role: 'assistant', content: [{ type: 'text', text: 'The checkout bundle builds cleanly.' }] },
  } as never)

  const ui = await $.ui.mount({ ...band('desktop'), props: { ...band('desktop').props, maxRows: 20, bodyColumns: 120 } })
  const closed = await ui.drawn()
  expect(hoverTextsFor(closed, 'hover:move:0')).toEqual(['1 done'])
  expect(hoverTextsFor(closed, 'hover:move:1')).toEqual(['1 active', 'Now: Check the page build'])
  expect(hoverTextsFor(closed, 'hover:move:2')).toEqual(['1 planned'])

  await ui.press({ key: 'move:1' })
  const openMoveTree = await ui.drawn()
  expect(hoverTextsFor(openMoveTree, 'hover:move:1')).toBe(undefined)
  expect(hoverTextsFor(openMoveTree, 'hover:move:0')).toEqual(['1 done'])
  expect(await ui.find({ type: 'Text', text: /^Learned: The checkout bundle builds cleanly\.$/ })).toBeDefined()
  expect(hoverTextsFor(openMoveTree, 'hover:step:todo:2')).toEqual(['2 actions'])
  expect(hoverTextsFor(openMoveTree, 'hover:dot:d-read')).toEqual(['Reading · Passed'])
  expect(hoverTextsFor(openMoveTree, 'hover:dot:d-check')).toEqual(['Check the page build · Passed'])

  await ui.press({ key: 'dot:d-read' })
  const litDotTree = await ui.drawn()
  expect(await ui.find({ type: 'Text', text: /^Reading$/ })).toBeDefined()
  expect(hoverTextsFor(litDotTree, 'hover:dot:d-read')).toBe(undefined)
  expect(hoverTextsFor(litDotTree, 'hover:dot:d-check')).toEqual(['Check the page build · Passed'])

  await ui.press({ key: 'step:todo:2' })
  const expandedStepTree = await ui.drawn()
  expect((await ui.find({ key: 'step:todo:2' }))?.props.label).toBe('Build the page ▾')
  expect(await ui.find({ type: 'Text', text: /^Build the page$/ })).toBe(undefined)
  expect(await ui.find({ type: 'Text', text: /^Learned: The checkout bundle builds cleanly\.$/ })).toBeDefined()
  expect(hoverTextsFor(expandedStepTree, 'hover:step:todo:2')).toBe(undefined)
  await ui.unmount()

  await $.tool.call({ tool: 'TodoWrite', todos: [{ content: 'Push everything to branches', status: 'in_progress' }] } as never)
  isError = true
  await $.tool.call({ tool: 'Bash', tool_use_id: 'd-fail', command: 'false', description: 'Check recent test failures' } as never)
  isError = false
  await $.session.append({
    door: 'response',
    origin: { kind: 'model', model: 'm' },
    uuid: 'u-push',
    message: { type: 'assistant', role: 'assistant', content: [{ type: 'text', text: 'Branch push checks need one rerun.' }] },
  } as never)
  const failUi = await $.ui.mount(band('desktop'))
  await failUi.press({ key: 'move:0' })
  await failUi.press({ key: 'dot:d-fail' })
  const pushStep = (await failUi.findAll({ type: 'Button' })).find(each => String(each.props.label).includes('Push everything to branches'))
  expect(pushStep).toBeDefined()
  await failUi.press({ key: String(pushStep?.key) })
  expect((await failUi.find({ key: String(pushStep?.key) }))?.props.label).toBe('Push everything to branches ▾')
  expect(await failUi.find({ type: 'Text', text: /^Push everything to branches$/ })).toBe(undefined)
  expect(await failUi.find({ type: 'Text', text: /^Learned: Branch push checks need one rerun\.$/ })).toBeDefined()
  await failUi.unmount()
})

test('idle and completed states omit doing, Now popovers, and duplicate goals across articles and gerunds', async ($, on) => {
  let label = 1
  on('model.classify' as never, ((_: unknown, e: { labels: string[] }) => ({ value: e.labels[label] })) as never)
  on('tool.call', () => ({ result: {} }))
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('turn.complete', () => ({ text: '' }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)
    return <Box />
  })

  await $.prompt.submit({ text: 'Build the page.', origin: { kind: 'composer' } } as never)
  await $.turn.start({ text: 'Build the page.', turnId: 't-idle' } as never)
  await $.tool.call({ tool: 'TodoWrite', todos: [{ content: 'Build the page', status: 'in_progress' }] } as never)
  const idleUi = await $.ui.mount(idle)
  await $.turn.complete({ answer: 'Still working on the page.', reason: 'answer' } as never)
  expect(await idleUi.find({ type: 'Text', text: /Not done/ })).toBeDefined()
  const idleTree = await idleUi.drawn()
  expect(await idleUi.find({ type: 'Text', text: /Building page/ })).toBe(undefined)
  expect(await idleUi.find({ type: 'Text', text: /⚑/ })).toBe(undefined)
  expect(hoverTextsFor(idleTree, 'hover:move:0')).toEqual(['1 planned'])

  await $.tool.call({ tool: 'TodoWrite', todos: [{ content: 'Build the page', status: 'completed' }] } as never)
  label = 0
  await $.turn.complete({ answer: 'Finished building the page.', reason: 'answer' } as never)
  expect(await idleUi.find({ type: 'Text', text: /Fully done/ })).toBeDefined()
  const doneTree = await idleUi.drawn()
  expect(await idleUi.find({ type: 'Text', text: /Building page/ })).toBe(undefined)
  expect(await idleUi.find({ type: 'Text', text: /⚑/ })).toBe(undefined)
  expect(hoverTextsFor(doneTree, 'hover:move:0')).toEqual(['1 done'])
  await idleUi.unmount()
})

test('Check status refreshes delegated sessions via status tools, settles done when cleared, and stays hidden for local tasks', async ($, on) => {
  const CHILD = 'session_01Child123456789ABCDEFGH'
  const called: Record<string, unknown>[] = []
  let tools: { name: string }[] = [{ name: 'mcp__remote_sessions__get_session' }]
  let getSessionReply: () => unknown = () => ({
    result: {},
    text: `{"ccr":{"id":"${CHILD}","status_bucket":"SESSION_STATUS_BUCKET_COMPLETED"}}`,
  })
  on('tool.list' as never, (() => ({ value: tools })) as never)
  on('tool.call', (_, e) => {
    called.push(e as Record<string, unknown>)
    if (String(e.tool).endsWith('__create_session')) {
      return { result: {}, text: `{"ccr":{"id":"${CHILD}","status_bucket":"SESSION_STATUS_BUCKET_WORKING"}}` } as never
    }
    if (String(e.tool).endsWith('__get_session') || String(e.tool).endsWith('__list_sessions')) {
      return getSessionReply() as never
    }
    return { result: {} } as never
  })
  on('prompt.submit', (_, e) => ({ text: e.text }) as never)
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('turn.complete', () => ({ text: '' }))
  on('classic.Stop' as never, (() => ({})) as never)
  on('model.classify' as never, ((_: unknown, e: { labels: string[] }) => ({ value: e.labels[0] })) as never)
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)
    return <Box />
  })

  await $.prompt.submit({ text: 'Run delegated work', origin: { kind: 'composer' } } as never)
  await $.turn.start({ text: 'Run delegated work', turnId: 't-wait' } as never)
  await $.tool.call({ tool: 'mcp__remote_sessions__create_session', title: 'Check docs', prompt: 'Check docs' } as never)
  await $.turn.complete({ answer: 'Everything is finished.', reason: 'answer' } as never)
  await $.classic.Stop({ background_tasks: [], session_crons: [] } as never)

  const ui = await $.ui.mount(idle)
  expect(await ui.find({ type: 'Text', text: /Waiting on: Check docs/ })).toBeDefined()
  expect((await ui.find({ type: 'Button', key: 'check' }))?.props.label).toBe('Check status')

  getSessionReply = () => ({ deny: 'Denied with token=Zq7canary' })
  await ui.press({ key: 'check' })
  expect(await ui.find({ type: 'Text', text: /Status check failed: Denied with token=\[hidden\]/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /Zq7/ })).toBe(undefined)
  expect(await ui.find({ type: 'Text', text: /Waiting on: Check docs/ })).toBeDefined()

  getSessionReply = () => ({
    result: {},
    text: `{"ccr":{"id":"${CHILD}","status_bucket":"SESSION_STATUS_BUCKET_COMPLETED"}}`,
  })
  await ui.press({ key: 'check' })
  expect(called.some(call => call['tool'] === 'mcp__remote_sessions__get_session' && call['session_id'] === CHILD)).toBe(true)
  expect(await ui.find({ type: 'Text', text: /Fully done/ })).toBeDefined()
  expect(await ui.find({ type: 'Button', key: 'check' })).toBe(undefined)

  await $.prompt.submit({ text: 'Watch list sessions', origin: { kind: 'composer' } } as never)
  await $.turn.start({ text: 'Watch list sessions', turnId: 't-list' } as never)
  await $.tool.call({ tool: 'mcp__remote_sessions__create_session', title: 'Build app', prompt: 'Build app' } as never)
  await $.turn.complete({ answer: 'Everything is finished.', reason: 'answer' } as never)
  await $.classic.Stop({ background_tasks: [], session_crons: [] } as never)
  tools = [{ name: 'mcp__remote_sessions__list_sessions' }]
  await ui.press({ key: 'check' })
  expect(called.some(call => call['tool'] === 'mcp__remote_sessions__list_sessions')).toBe(true)
  expect(await ui.find({ type: 'Text', text: /Fully done/ })).toBeDefined()

  await $.classic.Stop({ background_tasks: [{ id: 'bg-1', type: 'shell', status: 'running', description: 'Run slow suite' }], session_crons: [] } as never)
  expect(await ui.find({ type: 'Text', text: /Waiting on: Run slow suite/ })).toBeDefined()
  expect(await ui.find({ type: 'Button', key: 'check' })).toBe(undefined)
  await ui.unmount()
})

test('pressing Stuck or a failed dot shows the redacted failure reason when spare rows allow and hides secrets', async ($, on) => {
  on('tool.call', (_, e) =>
    e.tool === 'Bash'
      ? ({ result: {}, text: '\u001b[31m\u001b[0m\n  Error: failed with password=Zq7canary  \nstack trace line', isError: true } as never)
      : ({ result: {} } as never),
  )
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)
    return <Box />
  })
  await $.prompt.submit({ text: 'Run the suite', origin: { kind: 'composer' } } as never)
  await $.turn.start({ text: 'Run the suite', turnId: 't-fail-reason' } as never)
  await $.tool.call({
    tool: 'TodoWrite',
    todos: [
      { content: 'Fix the failing suite', status: 'in_progress' },
      { content: 'Verify the fix', status: 'pending' },
    ],
  } as never)
  await $.tool.call({ tool: 'Bash', tool_use_id: 'b-fail-1', command: 'npm test', description: 'Run unit tests' } as never)
  await $.tool.call({ tool: 'Bash', tool_use_id: 'b-fail-2', command: 'npm test', description: 'Run unit tests' } as never)

  const ui = await $.ui.mount(band('desktop'))
  await ui.press({ key: 'stuck' })
  expect(await ui.find({ type: 'Text', text: /^Run unit tests failed$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^Error: failed with password=\[hidden\]$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /Zq7canary/ })).toBe(undefined)
  await ui.press({ key: 'stuck' })

  await ui.press({ key: 'move:0' })
  await ui.press({ key: 'dot:b-fail-1' })
  expect(await ui.find({ type: 'Text', text: /^Run unit tests failed$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^Error: failed with password=\[hidden\]$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /Zq7canary/ })).toBe(undefined)
  await ui.unmount()

  const tight = await $.ui.mount({ ...band('terminal'), props: { ...band('terminal').props, maxRows: 6, bodyColumns: 120 } })
  expect(await tight.find({ type: 'Text', text: /^Run unit tests failed$/ })).toBeDefined()
  expect(await tight.find({ type: 'Text', text: /^Error: failed with password=\[hidden\]$/ })).toBe(undefined)
  await tight.unmount()
})

test('desktop hover lightboxes show failure reasons, helper counts, and Next step previews without leaking secrets', async ($, on) => {
  on('agent.spawn', (_, e) => ({ model: 'haiku', agentId: `agent-of-${e.tool_use_id}` }) as never)
  on('tool.call', async (_, e) => {
    if (e.tool === 'Agent') {
      await $.agent.spawn({ tool_use_id: e.tool_use_id, prompt: 'x', description: e.description, subagentType: 'Explore' } as never)
      return { result: { status: 'async_launched', agentId: `agent-of-${e.tool_use_id}` } } as never
    }
    if (e.tool === 'Bash') {
      return { result: { stderr: 'stderr fallback' }, text: 'Build broke with password=Zq7canary\nmore details', isError: true } as never
    }
    return { result: {} } as never
  })
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)
    return <Box />
  })

  await $.prompt.submit({ text: 'Repair the login flow and verify tests.', origin: { kind: 'composer' } } as never)
  await $.turn.start({ text: 'Repair the login flow and verify tests.', turnId: 't-lb' } as never)
  await $.tool.call({
    tool: 'TodoWrite',
    todos: [
      { content: 'Inspect the config', status: 'completed' },
      { content: 'Fix the login bug', status: 'in_progress' },
      { content: 'Verify the login flow', status: 'pending' },
      { content: 'Ship the update', status: 'pending' },
    ],
  } as never)
  await $.tool.call({ tool: 'Agent', tool_use_id: 'h-scan', description: 'Check login callers', prompt: 'x' } as never)
  await $.tool.call({ tool: 'Read', tool_use_id: 'hr-1', file_path: '/work/a.ts', agentId: 'agent-of-h-scan' } as never)
  await $.tool.call({ tool: 'Read', tool_use_id: 'hr-2', file_path: '/work/b.ts', agentId: 'agent-of-h-scan' } as never)
  await $.tool.call({ tool: 'Bash', tool_use_id: 'b-step', command: 'ls', description: 'Run unit tests' } as never)

  const ui = await $.ui.mount({ ...band('desktop'), props: { ...band('desktop').props, maxRows: 20, bodyColumns: 120 } })
  const closed = await ui.drawn()
  expect(hoverTextsFor(closed, 'hover:move:1')).toEqual([
    '1 active, 1 planned',
    'Failed: Run unit tests',
    'Build broke with password=[hidden]',
    'Next: Verify the login flow',
  ])
  expect(JSON.stringify(closed)).not.toContain('Zq7canary')

  await ui.press({ key: 'move:1' })
  const opened = await ui.drawn()
  expect(hoverTextsFor(opened, 'hover:step:todo:2')).toEqual([
    '2 actions (1 failed) · 2 helper calls',
    'Failed: Run unit tests',
    'Build broke with password=[hidden]',
  ])
  expect(hoverTextsFor(opened, 'hover:dot:b-step')).toEqual([
    'Run unit tests · Failed',
    'Build broke with password=[hidden]',
  ])
  expect(hoverTextsFor(opened, 'hover:dot:h-scan')).toEqual(['Helper: Check login callers · Running (2 helper calls)'])

  for (let i = 0; i < 6; i += 1) {
    await $.tool.call({ tool: 'Bash', tool_use_id: `b-stack-${i}`, command: 'ls', description: `Run stack check ${i}` } as never)
  }
  const stackedTree = await ui.drawn()
  expect(hoverTextsFor(stackedTree, 'hover:run:b-step')).toEqual([
    '7 actions (7 failed)',
    'Run unit tests -> Run stack check 5',
    'Failed: Build broke with password=[hidden]',
  ])
  expect(JSON.stringify(stackedTree)).not.toContain('Zq7canary')
  await ui.unmount()
})

test('pressing Waiting on opens the waiting drawer with redacted tasks, delegated sessions, and scheduled checks, toggles closed, and fits tight maxRows', async ($, on) => {
  const CHILD = 'session_01ChildWait123456789ABCD'
  on('tool.list' as never, (() => ({ value: [{ name: 'mcp__remote_sessions__get_session' }] })) as never)
  on('tool.call', (_, e) => {
    if (String(e.tool).endsWith('__create_session')) {
      return { result: {}, text: `{"ccr":{"id":"${CHILD}","status_bucket":"SESSION_STATUS_BUCKET_WORKING"}}` } as never
    }
    return { result: {} } as never
  })
  on('prompt.submit', (_, e) => ({ text: e.text }) as never)
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('turn.complete', () => ({ text: '' }))
  on('classic.Stop' as never, (() => ({})) as never)
  on('model.classify' as never, ((_: unknown, e: { labels: string[] }) => ({ value: e.labels[0] })) as never)
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)
    return <Box />
  })

  await $.prompt.submit({ text: 'Wait on tasks', origin: { kind: 'composer' } } as never)
  await $.turn.start({ text: 'Wait on tasks', turnId: 't-wait-panel' } as never)
  await $.tool.call({ tool: 'mcp__remote_sessions__create_session', title: 'Check docs', prompt: 'Check docs' } as never)
  await $.turn.complete({ answer: 'Everything is finished.', reason: 'answer' } as never)
  await $.classic.Stop({
    background_tasks: [
      { id: 'bg-1', type: 'shell', status: 'running', description: 'Run unit tests' },
      { id: 'bg-2', type: 'shell', status: 'running', description: 'Deploy password=Zq7canary' },
      { id: 'bg-3', type: 'subagent', status: 'running', description: 'Audit logs' },
    ],
    session_crons: [{ prompt: 'Check build' }],
  } as never)

  const ui = await $.ui.mount(idle)
  expect(await ui.find({ type: 'Button', key: 'waiting' })).toBeDefined()
  expect(await ui.find({ type: 'Button', key: 'close' })).toBe(undefined)

  await ui.press({ key: 'waiting' })
  expect(await ui.find({ type: 'Button', key: 'close' })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^⏳ Run unit tests$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^⏳ a command$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^⏳ Audit logs$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^⏳ Check docs$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^⏳ a scheduled check$/ })).toBeDefined()
  expect(JSON.stringify(await ui.drawn())).not.toContain('Zq7canary')

  await ui.press({ key: 'waiting' })
  expect(await ui.find({ type: 'Button', key: 'close' })).toBe(undefined)
  expect(await ui.find({ type: 'Text', text: /^⏳ a scheduled check$/ })).toBe(undefined)

  await ui.press({ key: 'waiting' })
  expect(await ui.find({ type: 'Button', key: 'close' })).toBeDefined()
  await ui.press({ key: 'close' })
  expect(await ui.find({ type: 'Button', key: 'close' })).toBe(undefined)

  await ui.press({ key: 'waiting' })
  expect(await ui.find({ type: 'Button', key: 'close' })).toBeDefined()
  await ui.unmount()

  const roomTwo = await $.ui.mount({ ...idle, props: { ...idle.props, maxRows: 6 } })
  expect(await roomTwo.find({ type: 'Text', text: /^⏳ Run unit tests$/ })).toBeDefined()
  expect(await roomTwo.find({ type: 'Text', text: /^\+4 more$/ })).toBeDefined()
  expect(await roomTwo.find({ type: 'Button', key: 'close' })).toBeDefined()
  await roomTwo.unmount()

  const roomOne = await $.ui.mount({ ...idle, props: { ...idle.props, maxRows: 3 } })
  expect(await roomOne.find({ type: 'Text', text: /^⏳ Run unit tests$/ })).toBeDefined()
  expect(await roomOne.find({ type: 'Text', text: /^\+4 more$/ })).toBe(undefined)
  expect(await roomOne.find({ type: 'Button', key: 'close' })).toBeDefined()
  await roomOne.unmount()

  const roomZero = await $.ui.mount({ ...idle, props: { ...idle.props, maxRows: 2 } })
  expect(await roomZero.find({ type: 'Text', text: /^⏳ Run unit tests$/ })).toBe(undefined)
  expect(await roomZero.find({ type: 'Button', key: 'close' })).toBe(undefined)
  await roomZero.unmount()

  await $.prompt.submit({ text: 'Next ask', origin: { kind: 'composer' } } as never)
  await $.turn.start({ text: 'Next ask', turnId: 't-wait-next' } as never)
  await $.turn.complete({ answer: 'Still waiting.', reason: 'answer' } as never)
  await $.classic.Stop({ background_tasks: [{ id: 'bg-4', type: 'shell', status: 'running', description: 'Tail logs' }], session_crons: [] } as never)
  const resetUi = await $.ui.mount(idle)
  expect(await resetUi.find({ type: 'Button', key: 'close' })).toBe(undefined)
  await resetUi.unmount()
})

test('pressing Not done or I stopped opens the remaining steps drawer, toggles closed, hides secrets, and fits tight maxRows', async ($, on) => {
  on('tool.call', () => ({ result: {} }))
  on('prompt.submit', (_, e) => ({ text: e.text }) as never)
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('turn.complete', () => ({ text: '' }))
  on('classic.Interrupt' as never, (() => ({})) as never)
  on('model.classify' as never, ((_: unknown, e: { labels: string[] }) => ({ value: e.labels[1] })) as never)
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)
    return <Box />
  })

  await $.prompt.submit({ text: 'Finish release', origin: { kind: 'composer' } } as never)
  await $.turn.start({ text: 'Finish release', turnId: 't-halted' } as never)
  await $.tool.call({
    tool: 'TodoWrite',
    todos: [
      { content: 'Already finished step', status: 'completed' },
      { content: 'Fix login with password=Zq7canary', status: 'in_progress' },
      { content: 'Verify checkout flow', status: 'pending' },
      { content: 'Deploy release build', status: 'pending' },
      { content: 'Clean up branches', status: 'pending' },
    ],
  } as never)
  await $.turn.complete({ answer: 'More steps remain.', reason: 'answer' } as never)

  const ui = await $.ui.mount(idle)
  expect(await ui.find({ type: 'Text', text: /Not done/ })).toBeDefined()
  expect(await ui.find({ type: 'Button', key: 'halted' })).toBeDefined()

  await ui.press({ key: 'halted' })
  expect(await ui.find({ type: 'Button', key: 'close' })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /Already finished step/ })).toBe(undefined)
  expect(await ui.find({ type: 'Text', text: /^○ Fix login with password=\[hidden\]$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^○ Verify checkout flow$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^○ Deploy release build$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^○ Clean up branches$/ })).toBeDefined()
  expect(JSON.stringify(await ui.drawn())).not.toContain('Zq7canary')

  await ui.press({ key: 'halted' })
  expect(await ui.find({ type: 'Button', key: 'close' })).toBe(undefined)

  await ui.press({ key: 'move:0' })
  expect(await ui.find({ key: 'step:todo:1' })).toBeDefined()
  await ui.press({ key: 'halted' })
  expect(await ui.find({ key: 'step:todo:1' })).toBe(undefined)
  expect(await ui.find({ type: 'Text', text: /^○ Verify checkout flow$/ })).toBeDefined()
  await ui.press({ key: 'close' })
  expect(await ui.find({ type: 'Button', key: 'close' })).toBe(undefined)
  await ui.unmount()

  const tight = await $.ui.mount({ ...idle, props: { ...idle.props, maxRows: 2 } })
  await tight.press({ key: 'halted' })
  expect(await tight.find({ type: 'Text', text: /^○ Fix login with password=\[hidden\]$/ })).toBeDefined()
  expect(await tight.find({ type: 'Text', text: /^○ Verify checkout flow$/ })).toBe(undefined)
  expect(await tight.find({ type: 'Button', key: 'close' })).toBeDefined()
  await tight.press({ key: 'close' })
  await tight.unmount()

  await $.classic.Interrupt({} as never)
  await $.turn.complete({ answer: 'Stopped early.', reason: 'aborted' } as never)
  const stoppedUi = await $.ui.mount(idle)
  expect(await stoppedUi.find({ type: 'Text', text: /I stopped/ })).toBeDefined()
  expect(await stoppedUi.find({ type: 'Button', key: 'halted' })).toBeDefined()
  await stoppedUi.press({ key: 'halted' })
  expect(await stoppedUi.find({ type: 'Text', text: /^○ Fix login with password=\[hidden\]$/ })).toBeDefined()
  await stoppedUi.press({ key: 'halted' })
  expect(await stoppedUi.find({ type: 'Button', key: 'close' })).toBe(undefined)
  await stoppedUi.unmount()

  await $.tool.call({
    tool: 'TodoWrite',
    todos: [{ content: 'Only step', status: 'completed' }],
  } as never)
  await $.classic.Interrupt({} as never)
  await $.turn.complete({ answer: 'Stopped after finishing.', reason: 'aborted' } as never)
  const emptyStopped = await $.ui.mount(idle)
  expect(await emptyStopped.find({ type: 'Button', key: 'halted' })).toBe(undefined)
  await emptyStopped.unmount()
})
