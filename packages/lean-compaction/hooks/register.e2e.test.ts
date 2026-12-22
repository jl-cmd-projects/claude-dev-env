import { expect, test } from 'claude-code/testing'

const LONG = 'Follow this line exactly. '.repeat(100)
const INTRO = 'The following skills were invoked EARLIER in this session.\n\n'
const onDisk = `### Skill: ledger\nPath: projectSettings:ledger\n\nBase directory for this skill: C:\\work\\skills\\ledger\n\n# Ledger\n\n---\n\n${LONG}\n\nARGUMENTS: add a refund of 12.50`
const bundled = `### Skill: code-review\nPath: bundled:code-review\n\n# Review\n\n${LONG}`
const attachment = (text: string) => ({ type: 'invoked_skills', text, origin: { kind: 'engine' } }) as never
const info = (scratchpadDir?: string) => ({ value: { transcriptPath: '/t.jsonl', scratchpadDir } }) as never

test('a skill with a folder becomes its name, its file and its arguments', async ($, on) => {
  on('session.info', () => info('/scratch'))
  on('prompt.attachment', (_, e) => ({ text: e.text }))
  const { text } = await $.prompt.attachment(attachment(INTRO + onDisk))
  expect(text).toMatch(/- ledger: C:\/work\/skills\/ledger\/SKILL\.md\n  Arguments then: add a refund of 12\.50/)
  expect(text?.includes(LONG)).toBe(false)
})

test('a skill with no folder is saved whole and pointed at', async ($, on) => {
  const written: Record<string, unknown> = {}
  on('session.info', () => info('/scratch'))
  on('fs.write', (_, e) => {
    written[e.path] = e.text
    return { value: undefined } as never
  })
  on('prompt.attachment', (_, e) => ({ text: e.text }))
  const { text } = await $.prompt.attachment(attachment(`${INTRO + onDisk}\n\n---\n\n${bundled}`))
  expect(text).toMatch(/- code-review: \/scratch\/earlier-skills\/code-review\.md/)
  expect(Object.values(written)).toEqual([bundled.trimEnd()])
})

test('a skill that cannot be saved keeps its full text', async ($, on) => {
  on('session.info', () => info())
  on('prompt.attachment', (_, e) => ({ text: e.text }))
  const { text } = await $.prompt.attachment(attachment(`${INTRO + onDisk}\n\n---\n\n${bundled}`))
  expect(text?.includes(bundled.trimEnd())).toBe(true)
  expect(text).toMatch(/- ledger: /)
})

test('text that holds no skill, and every other attachment, passes unchanged', async ($, on) => {
  on('session.info', () => info('/scratch'))
  on('prompt.attachment', (_, e) => ({ text: e.text }))
  expect((await $.prompt.attachment(attachment('A new layout.'))).text).toBe('A new layout.')
  const other = { type: 'skill_listing', text: onDisk, origin: { kind: 'engine' } } as never
  expect((await $.prompt.attachment(other)).text).toBe(onDisk)
})
