import { expect, test } from 'claude-code/testing'

const LONG = 'Draws a chart from a table of numbers '.repeat(6).trimEnd()
const attachment = (type: string, text: string) => ({ type, text, origin: { kind: 'engine' } }) as never
const echo = (on: never) => (on as unknown as (event: string, hook: (_: unknown, e: { text: string }) => unknown) => void)('prompt.attachment', (_, e) => ({ text: e.text }))

test('a rarely used tool moves behind ToolSearch and an everyday tool stays', async ($, on) => {
  const listen = on as unknown as (event: string, hook: (_: unknown, e: { description: string }) => unknown) => void
  listen('tool.describe', (_, e) => ({ description: e.description }))
  const describe = (tool: string) => $.tool.describe({ tool, description: 'text', provider: { plugin: 'engine', tier: 'core' } } as never)
  for (const tool of ['Workflow', 'ScheduleWakeup', 'ReadNotifications', 'SearchPlugins', 'SuggestPluginInstall', 'SuggestSkills', 'mcp__Claude_Browser__computer']) expect(await describe(tool)).toEqual({ description: 'text', isDeferred: true })
  for (const tool of ['Bash', 'PowerShell', 'ToolSearch']) expect((await describe(tool)).isDeferred).toBe(undefined)
})

test('a long description is cut, and the text around the list stays', async ($, on) => {
  echo(on as never)
  const { text } = await $.prompt.attachment(attachment('skill_listing', `Skills:\n\n- chart: ${LONG}\n- a:b: Short.\nClosing rule.\n</system-reminder>`))
  expect(text).toMatch(/^Skills:\n\n- chart: Draws a chart [^\n]{60,90}…\n- a:b: Short\.\nClosing rule\.\n<\/system-reminder>$/)
})

test('a description with a limit word, a quoted one and a saved skill file stay whole', async ($, on) => {
  echo(on as never)
  const limits = ['Always', 'Never', 'Must', 'Requires', 'Mandatory', 'Only', 'Solely', 'Not', 'Cannot', 'Avoid', 'Except', 'Unless', 'Skip', 'Before', 'After', 'Instead', 'Rather than', "Don't"]
  const listing = `${limits.map((limit, position) => `- ship${position}: ${LONG} ${limit}`).join('\n')}\n- mcp: "${LONG}"\n- ledger: C:/${'folder/'.repeat(20)}ledger.md`
  expect((await $.prompt.attachment(attachment('skill_listing', listing))).text).toBe(listing)
})

test('only the restating section leaves the instructions', async ($, on) => {
  echo(on as never)
  const rule = (name: string) => `Contents of ${name}:\n\n# ${name}\n\nDo it.\n\n`
  const before = `${rule('a.md')}## In Plain Words\n\nDo it, plainly.\n\n${rule('b.md')}## In Plain Words\nAgain.\n\n## Boundaries\nStay.\n</system-reminder>`
  expect((await $.prompt.attachment(attachment('instructions', before))).text).toBe(`${rule('a.md')}${rule('b.md')}## Boundaries\nStay.\n</system-reminder>`)
  const memory = `${rule('a.md')}## In Plain Words\nAgain.\n\nAuto-memory is shown below.\n`
  expect((await $.prompt.attachment(attachment('instructions', memory))).text).toBe(`${rule('a.md')}Auto-memory is shown below.\n`)
  expect((await $.prompt.attachment(attachment('instructions', `${rule('a.md')}## In Plain Words\nAgain.\n</system-reminder>`))).text).toBe(`${rule('a.md')}</system-reminder>`)
  const fenced = `Template:\n\n\`\`\`md\n## In Plain Words\nText\n\n## Limits\n\`\`\`\n\nNever push to main.\n\n${rule('b.md')}## In Plain Words\nOpen [the guide](guide.md).\n\n${rule('c.md')}## In Plain Words\nRead https://x.test/guide first.\n\n${rule('d.md')}## In Plain Words\nRead [the guide][g].\n\n${rule('e.md')}## In Plain Words\n\`\`\`\nrun\n\`\`\`\n`
  expect((await $.prompt.attachment(attachment('instructions', fenced))).text).toBe(fenced)
})
