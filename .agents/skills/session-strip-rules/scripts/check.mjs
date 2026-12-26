import { spawnSync } from 'node:child_process'
import { copyFileSync, createReadStream, mkdtempSync, rmSync, writeFileSync, existsSync } from 'node:fs'
import { homedir, tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { createInterface } from 'node:readline'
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
const hooksDir = dirname(stripPath)
const { reduce, view, EMPTY, HEADLINES } = await import(pathToFileURL(stripPath).href)
const { movesOf } = await import(pathToFileURL(join(hooksDir, 'moves.ts')).href)
const { EMPTY_JOURNAL } = await import(pathToFileURL(join(hooksDir, 'steps.ts')).href)

const MOST_STATES = 100_000
const maxOpen = values.overlap ? 2 : 1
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
  'PersonBeforeStuck',
  'StuckOnlyWhileWorking',
]

const made = (source, titles, statuses) => titles.flatMap(title => statuses.map(status => ({ source, title, status })))
const items = [...made('plan', [...TEXTS, ''], [...STATUSES, 'deleted', 'paused']), ...made('task', TEXTS, STATUSES)]
const itemLists = [[], ...items.map(a => [a]), ...items.flatMap(a => items.map(b => [a, b]))].map(list => list.map(({ source, title, status }, index) => ({ id: `${source}:${index + 1}`, title, status })))

const stepEvents = itemLists.map(list => ({ kind: 'listed', items: list }))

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
  for (const outcome of ['left', 'unknown', 'done', 'none']) out.push({ event: { kind: 'judged', outcome }, open, owed })
  for (const waitingFor of ['', 'Permission needed']) out.push({ event: { kind: 'heldUp', waitingFor }, open, owed })
  for (const stuckOn of ['', 'Run the tests']) out.push({ event: { kind: 'failing', stuckOn }, open, owed })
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
  JSON.stringify([strip.steps.map(s => [s.id, s.content, s.status]), strip.ask, strip.waits, strip.outcome, Boolean(strip.waitingFor), Boolean(strip.stuckOn), open, owed])

const states = []
const numberOf = new Map()

function numbered(state) {
  if (!numberOf.has(state)) numberOf.set(state, states.push(state) - 1)
  return numberOf.get(state)
}

const edgeOf = (from, to) => from * 2 ** 26 + to
const edgeWords = edge => `${states[Math.floor(edge / 2 ** 26)]}\n    -> ${states[edge % 2 ** 26]}`

const movesBySteps = new Map()

function movesFor(steps, isWorking) {
  const cacheKey = `${isWorking ? '1' : '0'}:${JSON.stringify(steps)}`
  if (!movesBySteps.has(cacheKey)) {
    const journal = {
      ...EMPTY_JOURNAL,
      steps: steps.map(step => ({ id: step.id, title: step.content, short: '', status: step.status, origin: 'plan', learned: '' })),
      currentStepId: steps.find(step => step.status === 'in_progress')?.id ?? '',
    }
    movesBySteps.set(cacheKey, movesOf(journal, isWorking))
  }
  return movesBySteps.get(cacheKey)
}

function broken({ strip, owed }) {
  const out = new Set()
  const named = strip.steps.filter(s => s.content !== '')
  const current = strip.steps.filter(s => s.status === 'in_progress')
  if (current.length > 1) out.add('OneCurrentStep')
  for (const isWorking of [false, true]) {
    const shownMoves = movesFor(strip.steps, isWorking)
    const nowMoves = shownMoves.filter(move => move.mark === 'now')
    if (nowMoves.length > 1) out.add('OneCurrentStep')
    if (!isWorking && nowMoves.length > 0) out.add('CurrentStepShown')
    if (isWorking && current.length > 0 && !nowMoves.some(move => move.steps.some(step => step.id === current[0].id)))
      out.add('CurrentStepShown')
  }
  for (const rows of [2, 3, 4, 6]) {
    for (const isWorking of [false, true]) {
      const lines = view(strip, isWorking, rows)
      const texts = lines.map(line => line.text)
      const isNeeded = owed || Boolean(strip.waitingFor)
      const isStuck = texts[0].startsWith('⚠️ Stuck on: ')
      if (isNeeded && !lines.some(line => line.tone === 'ask')) out.add('QuestionNeverHidden')
      if (isNeeded && texts[0] !== HEADLINES.needs) out.add('PersonBeforeStuck')
      if (isStuck ? !isWorking || !strip.stuckOn : isWorking && strip.stuckOn && !isNeeded) out.add('StuckOnlyWhileWorking')
      if (new Set(texts).size !== texts.length) out.add('NothingShownTwice')
      if (lines[0].text === HEADLINES.done && named.some(s => s.status !== 'completed'))
        out.add('DoneNeverWithUnfinished')
      if (lines[0].text === HEADLINES.done && (strip.waits > 0 || strip.outcome !== 'done')) out.add('DoneOnlyWhenJudged')
    }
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
      if (to !== from) edges.add(edgeOf(numbered(from), numbered(to)))
      if (seen.has(to)) continue
      seen.set(to, { from, event, note })
      queue.push(next)
      if (seen.size > MOST_STATES) throw new Error('The reducer reaches far more states than the model allows.')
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
    strip: { steps: vars.steps.map(s => ({ id: s.id, content: s.text, status: s.status })), ask: vars.ask, waits: vars.waits, outcome: vars.outcome, waitingFor: vars.held, stuckOn: vars.stuck },
    open: vars.open.sort(),
    owed: vars.owed,
  })
}

async function model() {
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
    const named = []
    const nameOf = new Map()
    const place = name => nameOf.get(name) ?? (nameOf.set(name, named.push(name) - 1), named.length - 1)
    const links = new Set()
    for await (const line of createInterface({ input: createReadStream(join(work, 'graph.dot')) })) {
      const link = /^(-?\d+) -> (-?\d+)/.exec(line)
      const node = /^(-?\d+) \[label="((?:\\.|[^"\\])*)"/.exec(line)
      if (link) links.add(edgeOf(place(link[1]), place(link[2])))
      else if (node) nodes.set(node[1], fromTla(node[2]))
    }
    const stateAt = named.map(name => numbered(nodes.get(name)))
    const edges = new Set()
    for (const link of links) {
      const from = stateAt[Math.floor(link / 2 ** 26)]
      const to = stateAt[link % 2 ** 26]
      if (from !== to) edges.add(edgeOf(from, to))
    }
    return { broke, states: new Set(nodes.values()), edges }
  } finally {
    rmSync(work, { recursive: true, force: true })
  }
}

const describe = ({ event, note }) => `${JSON.stringify(event)}${note ? ` (${note} returns)` : ''}`

const code = walk()
const spec = await model()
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
  console.log(`  strip then shows: ${view(strip, false, 6).map(line => line.text).join(' | ')}`)
}

const missing = [...code.edges].filter(edge => !spec.edges.has(edge))
const extra = [...spec.edges].filter(edge => !code.edges.has(edge))
const sameStates = spec.states.size === code.seen.size && [...code.seen.keys()].every(state => spec.states.has(state))
const isSame = sameStates && missing.length === 0 && extra.length === 0
console.log(`\nModelMatchesCode: ${isSame ? 'yes' : 'NO'}`)
if (!isSame) {
  const [first, source] = missing.length ? [missing[0], 'only in code'] : [extra[0], 'only in model']
  if (first) console.log(`  ${source}: ${edgeWords(first)}\n  (${missing.length} only in code, ${extra.length} only in model)`)
}
process.exit(isSame && spec.broke.size === 0 && code.found.size === 0 ? 0 : 1)
