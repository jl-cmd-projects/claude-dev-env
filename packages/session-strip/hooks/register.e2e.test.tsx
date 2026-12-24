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
