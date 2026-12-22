import { expect, test } from 'claude-code/testing'

const LONG = 'Follow this line exactly. '.repeat(100).trimEnd()
const INTRO = 'The following skills were invoked EARLIER in this session.\n\n'
const ledger = `### Skill: ledger\nPath: projectSettings:ledger\n\nBase directory for this skill: C:\\work\\skills\\ledger\n\n# Ledger\n\n---\n\n${LONG}\n\nARGUMENTS: add a refund of 12.50`
const bundled = `### Skill: dataviz\nPath: bundled:dataviz\n\n${LONG}`
const block = (...sections: string[]) => INTRO + sections.join('\n\n---\n\n')
const attachment = (type: string, text: string) => ({ type, text, origin: { kind: 'engine' } }) as never

const engine = (on: never, scratchpadDir: string | undefined, isWritable = true) => {
  const listen = on as unknown as (event: string, hook: (_: unknown, e: { path: string; text: string }) => unknown) => void
  const files: Record<string, string> = {}
  listen('session.info', () => ({ value: { transcriptPath: '/t.jsonl', scratchpadDir } }))
  listen('prompt.attachment', (_, e) => ({ text: e.text }))
  listen('fs.write', (_, e) => {
    if (!isWritable) throw new Error('disk full')
    files[e.path.replace(/^.*[\\/]/, '')] = e.text
    return { value: undefined }
  })
  return files
}

test('each skill is saved whole and replaced by its file', async ($, on) => {
  const files = engine(on as never, 'C:\\scratch')
  const { text } = await $.prompt.attachment(attachment('invoked_skills', block(ledger, bundled)))
  expect(files).toEqual({ 'ledger.md': ledger, 'dataviz.md': bundled })
  expect(text).toMatch(/- ledger: C:\/scratch\/earlier-skills\/ledger\.md\n- dataviz: C:\/scratch\/earlier-skills\/dataviz\.md$/)
  expect(text?.includes(LONG)).toBe(false)
})

test('names that differ only in punctuation, case or script get their own files', async ($, on) => {
  const files = engine(on as never, '/scratch')
  const names = ['a:b', 'a-b', 'A-b', '日本語', '中文']
  await $.prompt.attachment(attachment('invoked_skills', block(...names.map(name => `### Skill: ${name}\nPath: x\n\nabout ${name}`))))
  expect(new Set(Object.keys(files).map(path => path.toLowerCase())).size).toBe(names.length)
})

test('a compaction after a resume keeps the saved text and still lists every skill', async ($, on) => {
  const files = engine(on as never, '/scratch')
  const first = await $.prompt.attachment(attachment('invoked_skills', block(ledger, bundled)))
  await $.prompt.attachment(attachment('skill_listing', 'listing'))
  const again = await $.prompt.attachment(attachment('invoked_skills', block(`### Skill: ledger\nPath: projectSettings:ledger\n\n${first.text}`)))
  expect(files['ledger.md']).toBe(ledger)
  expect(again.text).toBe(first.text)
  expect((await $.prompt.attachment(attachment('skill_listing', 'listing'))).text).toBe('listing')
  expect((await $.prompt.attachment(attachment('skill_listing', 'listing'))).text).toMatch(/^listing\n\nSkills loaded earlier[^]*- ledger: [^]*- dataviz: /)
})

test('a skill that cannot be saved keeps its full text', async ($, on) => {
  engine(on as never, '/scratch', false)
  expect((await $.prompt.attachment(attachment('invoked_skills', block(ledger)))).text).toBe(block(ledger))
})

test('with no scratch folder, every skill keeps its full text', async ($, on) => {
  engine(on as never, undefined)
  expect((await $.prompt.attachment(attachment('invoked_skills', block(ledger, bundled)))).text).toBe(block(ledger, bundled))
})

test('a listing with no earlier skill, and a subagent, pass unchanged', async ($, on) => {
  engine(on as never, '/scratch')
  expect((await $.prompt.attachment(attachment('skill_listing', 'listing'))).text).toBe('listing')
  const inSubagent = { type: 'invoked_skills', text: block(ledger), origin: { kind: 'engine' }, agentId: 'a1' } as never
  expect((await $.prompt.attachment(inSubagent)).text).toBe(block(ledger))
})
