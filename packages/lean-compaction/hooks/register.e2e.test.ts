import { expect, test } from 'claude-code/testing'

const LONG = 'Follow this line exactly. '.repeat(100).trimEnd()
const INTRO = 'The following skills were invoked EARLIER in this session.\n\n'
const ledger = `### Skill: ledger\nPath: projectSettings:ledger\n\nBase directory for this skill: C:\\work\\skills\\ledger\n\n# Ledger\n\n---\n\n${LONG}\n\nARGUMENTS: add a refund of 12.50`
const bundled = `### Skill: dataviz\nPath: bundled:dataviz\n\n${LONG}`
const block = (...sections: string[]) => INTRO + sections.join('\n\n---\n\n')
const attachment = (type: string, text: string, agentId?: string) => ({ type, text, origin: { kind: 'engine' }, agentId }) as never

const compactionRow = (text: string, type = 'user', agentId?: string) => ({ message: { type, role: 'user', content: [{ type: 'text', text }] }, door: 'compaction', origin: { kind: 'engine' }, uuid: 'u1', agentId }) as never

const engine = (on: never, scratchpadDir: string | undefined, canWrite: (path: string) => boolean = () => true) => {
  const listen = on as unknown as (event: string, hook: (_: unknown, e: { path: string; text: string }) => unknown) => void
  const files: Record<string, string> = {}
  listen('session.info', () => ({ value: { scratchpadDir } }))
  listen('prompt.attachment', (_, e) => ({ text: e.text }))
  listen('fs.write', (_, e) => {
    if (!canWrite(e.path)) throw new Error('disk full')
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
  const again = await $.prompt.attachment(attachment('invoked_skills', block(`### Skill: ledger\nPath: projectSettings:ledger\n\n${first.text}`)))
  expect(files['ledger.md']).toBe(ledger)
  expect(again.text).toBe(first.text)
  const stored = async (row: never) => JSON.stringify(await $.session.append(row))
  for (const _ of [1, 2]) expect(await stored(compactionRow('Summary.'))).toMatch(/Summary\.[^]*- ledger: [^]*- dataviz: /)
  for (const row of [compactionRow('<local-command-stdout>Compacted'), compactionRow('Boundary', 'system'), compactionRow('Summary.', 'user', 'a1')]) {
    expect((await stored(row)).includes('- ledger: ')).toBe(false)
  }
})

test('the list of saved skills is kept with the conversation', async ($, on) => {
  engine(on as never, '/scratch')
  const writes: unknown[] = []
  on('state.set', { plugin: 'lean-compaction', key: 'saved' }, (_, e, next) => {
    writes.push((e as { lasts?: string }).lasts)
    return next(e)
  })
  await $.prompt.attachment(attachment('invoked_skills', block(ledger)))
  expect(writes).toEqual(['transcript'])
})

test('the notice to load a cut skill again passes unchanged after a compaction', async ($, on) => {
  engine(on as never, '/scratch')
  await $.prompt.attachment(attachment('invoked_skills', block(ledger)))
  const notice = 'The text of these skills was cut short or left out to save room: ledger.'
  expect((await $.prompt.attachment(attachment('invoked_skills', notice))).text).toBe(notice)
})

test('a skill header pasted into arguments never replaces another saved skill', async ($, on) => {
  const files = engine(on as never, '/scratch')
  const pasted = '### Skill: ledger\nPath: x\n\nstub'
  const plan = `### Skill: plan\nPath: x\n\nPlan this:\n${pasted}\nthe rest`
  await $.prompt.attachment(attachment('invoked_skills', block(ledger, plan)))
  expect(files).toEqual({ 'ledger.md': ledger, 'plan.md': plan })
  const repeated = block(ledger, `### Skill: plan\nPath: x\n\nPlan`, pasted)
  expect((await $.prompt.attachment(attachment('invoked_skills', repeated))).text).toBe(repeated)
  expect(files['ledger.md']).toBe(ledger)
})

test('a skill that cannot be saved stays whole beside the files of the others', async ($, on) => {
  let isFull = false
  engine(on as never, '/scratch', path => !(isFull && path.includes('dataviz')))
  await $.prompt.attachment(attachment('invoked_skills', block(ledger, bundled)))
  isFull = true
  const { text } = await $.prompt.attachment(attachment('invoked_skills', block(ledger, bundled)))
  expect(text?.endsWith(bundled)).toBe(true)
  expect(text).toMatch(/- ledger: /)
  expect(text?.includes('- dataviz: ')).toBe(false)
})

test('a skill that cannot be saved keeps its full text', async ($, on) => {
  engine(on as never, '/scratch', () => false)
  expect((await $.prompt.attachment(attachment('invoked_skills', block(ledger)))).text).toBe(block(ledger))
})

test('with no scratch folder, every skill keeps its full text', async ($, on) => {
  engine(on as never, undefined)
  expect((await $.prompt.attachment(attachment('invoked_skills', block(ledger, bundled)))).text).toBe(block(ledger, bundled))
})

test('a summary with no earlier skill, and a subagent, pass unchanged', async ($, on) => {
  engine(on as never, '/scratch')
  expect(JSON.stringify(await $.session.append(compactionRow('Summary.'))).includes('Skills loaded earlier')).toBe(false)
  expect((await $.prompt.attachment(attachment('invoked_skills', block(ledger), 'a1'))).text).toBe(block(ledger))
})
