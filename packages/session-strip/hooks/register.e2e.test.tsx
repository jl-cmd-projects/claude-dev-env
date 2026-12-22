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
