import type { On } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import type { Engine } from 'claude-code/testing'

const BAND_PROPS = { hasSurvey: false, isCollapsed: false, isWorking: true, maxRows: 24, bodyColumns: 100, scroll: { offset: 0, bodyRows: 24 }, view: {} }
const SURFACES = ['desktop', 'terminal', 'vscode', 'mobile'] as const
const band = <S extends (typeof SURFACES)[number]>(surface: S, isWorking = true) =>
  ({ plugin: 'agent-map', component: 'AbovePrompt', surface, props: { ...BAND_PROPS, isWorking } }) as const


function engine(on: On): void {
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)
    return <Box />
  })
}

const prompt = ($: Engine, text: string, command?: string) =>
  $.prompt.submit({ text, wait: false, origin: { kind: 'composer' }, ...(command ? { command: { name: command, args: '' } } : {}) } as never)

const mounted = ($: Engine, surface: (typeof SURFACES)[number] = 'desktop', isWorking = true) => $.ui.mount(band(surface, isWorking))
type Mounted = Awaited<ReturnType<typeof mounted>>

const nowOn = async (ui: Mounted) => (await ui.findAll({ type: 'Text' })).find(text => text.props['size'] === 'title')

test('a new request is being read', async ($, on) => {
  mock.clock(on)
  engine(on)
  for (const surface of SURFACES) {
    const ui = await mounted($, surface)
    expect(await nowOn(ui)).toBeUndefined()
    await prompt($, 'Make the login test pass today')
    expect((await nowOn(ui))?.text).toBe('Reading your request')
    await ui.unmount()
    const idle = await mounted($, surface, false)
    expect(await nowOn(idle)).toBeUndefined()
    await idle.unmount()
    await prompt($, ' ')
  }
})
