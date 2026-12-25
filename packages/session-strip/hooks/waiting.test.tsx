import { expect, test } from 'claude-code/testing'

const idle = {
  plugin: 'session-strip',
  component: 'AbovePrompt',
  props: { hasSurvey: false, isCollapsed: false, isWorking: false, maxRows: 20, bodyColumns: 80, scroll: { offset: 0, bodyRows: 20 }, view: {} },
  surface: 'desktop',
} as const

test('stopping one of two background jobs takes it off the waiting line, and stopping the last ends the wait', async ($, on) => {
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('turn.complete', () => ({ text: '' }))
  on('classic.Stop' as never, (() => ({})) as never)
  on('model.classify' as never, ((_: unknown, e: { labels: string[] }) => ({ value: e.labels[0] })) as never)
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  const shows = async (words: string) => {
    let row: unknown
    for (let look = 0; row === undefined && look < 100; look += 1) {
      const ui = await $.ui.mount(idle)
      row = await ui.find({ type: 'Text', text: new RegExp(words) })
      await ui.unmount()
    }
    expect(row).toBeDefined()
  }
  const stop = (id: string) => {
    const text = `<task-notification>\n<task-id>${id}</task-id>\n<status>killed</status>\n</task-notification>`
    return $.session.append({ origin: { kind: 'engine' }, message: { role: 'user', content: [{ type: 'text', text }] } } as never)
  }
  const job = (id: string, description: string) => ({ id, type: 'shell', status: 'running', description })
  await $.turn.start({ turnId: 't1', text: 'build it all' } as never)
  await $.classic.Stop({ background_tasks: [job('b1', 'Run the slow build'), job('b2', 'Run the long check')], session_crons: [] } as never)
  await $.turn.complete({ answer: 'Everything is finished.', reason: 'answer' } as never)
  await shows('Waiting on: Run the slow build · Run the long check')
  await stop('b1')
  await shows('Waiting on: Run the long check')
  await stop('b2')
  await shows('Fully done')
})
