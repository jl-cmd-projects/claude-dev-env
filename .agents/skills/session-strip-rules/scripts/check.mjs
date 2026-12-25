import { spawnSync } from 'node:child_process'
import { copyFileSync, mkdtempSync, readFileSync, rmSync, writeFileSync, existsSync } from 'node:fs'
import { homedir, tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { parseArgs } from 'node:util'

const here = dirname(fileURLToPath(import.meta.url))
const { values } = parseArgs({ options: { strip: { type: 'string' }, overlap: { type: 'boolean' } } })
const stripPath = resolve(values.strip ?? join(here, '../../../../packages/session-strip/hooks/strip.ts'))
const jar = process.env.TLA2TOOLS_JAR ?? join(homedir(), 'tools', 'tla2tools-1.7.4.jar')
if (!existsSync(jar)) {
  console.error(`No TLC jar at ${jar}. Set TLA2TOOLS_JAR to tla2tools.jar from tlaplus release v1.7.4.`)
  process.exit(2)
}
const { reduce, view, EMPTY, HEADLINES } = await import(pathToFileURL(stripPath).href)
const { movesOf } = await import(pathToFileURL(join(dirname(stripPath), 'moves.ts')).href)
const { record } = await import(pathToFileURL(join(dirname(stripPath), 'journal.ts')).href)
const { EMPTY_JOURNAL } = await import(pathToFileURL(join(dirname(stripPath), 'steps.ts')).href)

const recordOf = steps => record(EMPTY_JOURNAL, { kind: 'planned', items: steps.map(step => ({ title: step.content, status: step.status })) })

const maxOpen = values.overlap ? 2 : 1
const IDS = ['1', '2']
const TEXTS = ['A', 'B']
const QUESTIONS = ['q1?', 'q2?']
const STATUSES = ['pending', 'in_progress', 'completed']
const RULES = [
  'QuestionNeverHidden',
  'NothingShownTwice',
  'DoneNeverWithUnfinished',
  'DoneOnlyWhenJudged',
  'OneCurrentStep',
  'CurrentStepShown',
]

const items = TEXTS.flatMap(content => [...STATUSES, 'deleted'].map(status => ({ content, status })))
const itemLists = [[], ...items.map(a => [a]), ...items.flatMap(a => items.map(b => [a, b]))]

const stepEvents = [
  ...itemLists.map(list => ({ kind: 'listed', items: list })),
  ...[false, true].flatMap(advance =>
    [[], [1], [2], [1, 2]].flatMap(done => [0, 1, 2].map(start => ({ kind: 'moved', advance, done, start }))),
  ),
  ...IDS.flatMap(id => TEXTS.map(content => ({ kind: 'created', id, content }))),
  ...IDS.flatMap(id =>
    [...TEXTS, ''].flatMap(content => [...STATUSES, 'deleted', ''].map(status => ({ kind: 'changed', id, content, status }))),
  ),
]

function moves(node) {
  const { strip, open, owed } = node
  const out = stepEvents.map(event => ({ event, open, owed }))
  if (open.length < maxOpen)
    for (const question of QUESTIONS.filter(q => !open.includes(q)))
      out.push({ event: { kind: 'asked', question }, open: [...open, question].sort(), owed: true })
  for (const question of open) {
    const rest = open.filter(q => q !== question)
    out.push({ event: { kind: 'answered' }, open: rest, owed: rest.length > 0, note: `call ${question}` })
  }
  for (const outcome of ['left', 'unknown', 'done']) out.push({ event: { kind: 'judged', outcome }, open, owed })
  for (const count of [0, 1]) out.push({ event: { kind: 'waiting', count }, open, owed })
  if (open.length === 0) {
    out.push({ event: { kind: 'replied' }, open, owed: false })
    out.push({ event: { kind: 'started' }, open, owed })
    for (const question of ['', ...QUESTIONS])
      for (const reason of ['answer', 'aborted'])
        out.push({ event: { kind: 'finished', answer: question, reason }, open, owed: owed || question !== '' })
  }
  return out.map(move => ({ note: move.note, event: move.event, next: { strip: reduce(strip, move.event), open: move.open, owed: move.owed } }))
}

const key = ({ strip, open, owed }) =>
  JSON.stringify([strip.steps.map(s => [s.id, s.content, s.status]), strip.ask, strip.waits, strip.outcome, open, owed])

function broken({ strip, owed }) {
  const out = new Set()
  const named = strip.steps.filter(s => s.content !== '')
  const current = strip.steps.filter(s => s.status === 'in_progress').length
  if (current > 1) out.add('OneCurrentStep')
  for (const isWorking of [false, true]) {
    const lines = view(strip, isWorking)
    const texts = lines.map(line => line.text)
    const moves = movesOf(recordOf(named), isWorking)
    const labels = moves.map(move => move.label)
    const marked = moves.filter(move => move.mark === 'now')
    if (owed && !lines.some(line => line.tone === 'ask')) out.add('QuestionNeverHidden')
    if (new Set(texts).size !== texts.length || new Set(labels).size !== labels.length) out.add('NothingShownTwice')
    if (lines[0].text === HEADLINES.done && named.some(s => s.status !== 'completed'))
      out.add('DoneNeverWithUnfinished')
    if (lines[0].text === HEADLINES.done && (strip.waits > 0 || strip.outcome !== 'done')) out.add('DoneOnlyWhenJudged')
    if (marked.length > 1) out.add('OneCurrentStep')
    if (isWorking && current > 0 && !marked[0]?.steps.some(step => step.status === 'in_progress')) out.add('CurrentStepShown')
  }
  return out
}

function walk() {
  const start = { strip: EMPTY, open: [], owed: false }
  const seen = new Map([[key(start), null]])
  const queue = [start]
  const edges = new Set()
  const found = new Map()
  for (let head = 0; head < queue.length; head++) {
    const node = queue[head]
    const from = key(node)
    for (const rule of broken(node)) if (!found.has(rule)) found.set(rule, from)
    for (const { event, note, next } of moves(node)) {
      const to = key(next)
      if (to !== from) edges.add(`${from}>${to}`)
      if (seen.has(to)) continue
      seen.set(to, { from, event, note })
      queue.push(next)
      if (seen.size > 20000) throw new Error('The reducer reaches far more states than the model allows.')
    }
  }
  const trace = last => {
    const path = []
    for (let step = seen.get(last); step; step = seen.get(step.from)) path.unshift(step)
    return path
  }
  return { seen, edges, found: new Map([...found].map(([rule, at]) => [rule, { path: trace(at), at }])) }
}

const TOKENS = { '<<': '[', '>>': ']', '[': '{', ']': '}', '{': '[', '}': ']', TRUE: 'true', FALSE: 'false' }

function fromTla(label) {
  const text = label.replace(/\\(n|\\|")/g, (_, c) => (c === 'n' ? '\n' : c))
  const vars = {}
  for (const part of text.split(/(?:^|\n)\/\\ /).filter(Boolean)) {
    const [, name, value] = /^(\w+) = ([\s\S]*)$/.exec(part.trim())
    vars[name] = JSON.parse(value.replace(/<<|>>|[[\]{}]|(\w+) \|-> |TRUE|FALSE/g, (token, field) => (field ? `"${field}":` : TOKENS[token])))
  }
  return key({
    strip: { steps: vars.steps.map(s => ({ id: s.id, content: s.text, status: s.status })), ask: vars.ask, waits: vars.waits, outcome: vars.outcome },
    open: vars.open.sort(),
    owed: vars.owed,
  })
}

function model() {
  const work = mkdtempSync(join(tmpdir(), 'session-strip-tlc-'))
  try {
    copyFileSync(join(here, '../model/SessionStrip.tla'), join(work, 'SessionStrip.tla'))
    writeFileSync(join(work, 'SessionStrip.cfg'), ['SPECIFICATION Spec', `CONSTANT MaxOpen = ${maxOpen}`, ...RULES.map(rule => `INVARIANT ${rule}`), ''].join('\n'))
    const run = spawnSync(
      'java',
      ['-XX:+UseParallelGC', '-cp', jar, 'tlc2.TLC', '-workers', '1', '-continue', '-deadlock', '-metadir', join(work, 'states'), '-dump', 'dot', join(work, 'graph'), 'SessionStrip.tla'],
      { cwd: work, encoding: 'utf8', maxBuffer: 1 << 29 },
    )
    const out = `${run.stdout}${run.stderr}`
    if (!/\d+ states generated, \d+ distinct states found, 0 states left on queue/.test(out)) {
      console.error(out.slice(-4000))
      return null
    }
    const broke = new Set([...out.matchAll(/Invariant (\w+) is violated/g)].map(match => match[1]))
    const nodes = new Map()
    const links = []
    for (const line of readFileSync(join(work, 'graph.dot'), 'utf8').split('\n')) {
      const link = /^(-?\d+) -> (-?\d+)/.exec(line)
      const node = /^(-?\d+) \[label="((?:\\.|[^"\\])*)"/.exec(line)
      if (link) links.push([link[1], link[2]])
      else if (node) nodes.set(node[1], fromTla(node[2]))
    }
    const edges = new Set(links.filter(([a, b]) => a !== b).map(([a, b]) => `${nodes.get(a)}>${nodes.get(b)}`))
    return { broke, states: new Set(nodes.values()), edges }
  } finally {
    rmSync(work, { recursive: true, force: true })
  }
}

const describe = ({ event, note }) => `${JSON.stringify(event)}${note ? ` (${note} returns)` : ''}`

const code = walk()
const spec = model()
if (!spec) process.exit(2)

console.log(`code   ${stripPath}`)
console.log(`states model ${spec.states.size}, code ${code.seen.size}; steps model ${spec.edges.size}, code ${code.edges.size}; MaxOpen ${maxOpen}`)
for (const rule of RULES) {
  const hit = code.found.get(rule)
  console.log(`\n${rule}: model ${spec.broke.has(rule) ? 'BROKEN' : 'holds'}, code ${hit ? 'BROKEN' : 'holds'}`)
  if (!hit) continue
  hit.path.forEach((step, index) => console.log(`  ${index + 1}. ${describe(step)}`))
  const [steps, ask, waits, outcome] = JSON.parse(hit.at)
  const strip = { steps: steps.map(([id, content, status]) => ({ id, content, status })), ask, waits, outcome }
  console.log(`  strip then shows: ${view(strip, false).map(line => line.text).join(' | ')}`)
}

const missing = [...code.edges].filter(edge => !spec.edges.has(edge))
const extra = [...spec.edges].filter(edge => !code.edges.has(edge))
const sameStates = spec.states.size === code.seen.size && [...code.seen.keys()].every(state => spec.states.has(state))
const isSame = sameStates && missing.length === 0 && extra.length === 0
console.log(`\nModelMatchesCode: ${isSame ? 'yes' : 'NO'}`)
if (!isSame) {
  const [first, source] = missing.length ? [missing[0], 'only in code'] : [extra[0], 'only in model']
  if (first) console.log(`  ${source}: ${first.replace('>', '\n    -> ')}\n  (${missing.length} only in code, ${extra.length} only in model)`)
}
process.exit(isSame && spec.broke.size === 0 && code.found.size === 0 ? 0 : 1)
