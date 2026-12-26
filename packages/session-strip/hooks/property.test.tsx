import type { On } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import type { Engine } from 'claude-code/testing'

import type { Journal } from '../types'
import { stuckOn } from './journal.ts'
import { EMPTY_JOURNAL } from './steps.ts'
import { HEADLINES } from './strip.ts'

const SEEDS = [1, 7, 23, 99, 1234, 4321, 8675, 31337, 65535, 271828, 314159, 602214]
const EVENTS_PER_RUN = 60
const EVENTS_PER_LOOK = 6
const FEWEST_ROWS = 4
const LONGEST_DRAWN = 102
const ARCHIVE_TOOL = 'mcp__ccd_session_mgmt__archive_session'
const CANARY = 'hunter2FAKE'
const SPOILED = /undefined|\[object|NaN|[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/
const SURFACES = ['desktop', 'terminal', 'vscode', 'mobile'] as const

type Node = { type?: string; props?: Record<string, unknown>; children?: unknown[] }
type Random = { below: (limit: number) => number; pick: <T>(held: readonly T[]) => T }
type World = { stored: Map<string, { value: unknown; version: number }>; asked: string[] }

function seeded(seed: number): Random {
  let state = seed >>> 0
  const below = (limit: number): number => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0
    return Math.floor((state / 4294967296) * limit)
  }
  return { below, pick: held => held[below(held.length)]! }
}

const SECRET_SHAPES = [
  `export API_TOKEN=${CANARY}`,
  `password: ${CANARY}`,
  `The password is ${CANARY}`,
  `Is the password ${CANARY} still right?`,
  `deploy --auth-token ${CANARY}`,
  `curl -u admin:${CANARY} https://a.test`,
  `https://admin:${CANARY}@a.test/path`,
  `Authorization: Bearer ${CANARY}`,
  `use secret ${CANARY} here`,
]
const NOISE = ['', ' ', '\u0000', '\u202egnp.txt', '🚀'.repeat(200), '頁面'.repeat(300), 'word '.repeat(2000), '<svg onload=x>', '{"a":', 'x'.repeat(9000), 'line\none\r\ntwo', '../../etc', 'Rebuild the page', 'Shall I ship it?', 'README', 'MARK1 fails']

const anyText = (random: Random): string => {
  const choice = random.below(6)
  if (choice === 0) return `${random.pick(NOISE)}\n${random.pick(SECRET_SHAPES)}`
  return choice === 1 ? random.pick(SECRET_SHAPES) : random.pick(NOISE)
}
const status = (random: Random): string => random.pick(['pending', 'in_progress', 'completed', 'deleted', 'nonsense', ''])

const journalOf = (world: World): Journal => (world.stored.get('journal')?.value as { value?: Journal } | undefined)?.value ?? EMPTY_JOURNAL

function engine(on: On, random: Random): World {
  const world: World = { stored: new Map(), asked: [] }
  on('state.get' as never, ((_: unknown, e: { key: string }) => ({ value: world.stored.get(e.key) ?? { value: undefined, version: 0 } })) as never)
  on('state.set' as never, ((_: unknown, e: { key: string; value: unknown }) => {
    const version = (world.stored.get(e.key)?.version ?? 0) + 1
    world.stored.set(e.key, { value: e.value, version })
    return { value: { isSet: true, version } }
  }) as never)
  on('model.classify' as never, ((_: unknown, e: { labels: string[] }) => {
    world.asked.push(JSON.stringify(e))
    return { value: random.pick([...e.labels, e.labels[0], 'perhaps']) }
  }) as never)
  on('tool.list' as never, (() => ({ value: [{ name: ARCHIVE_TOOL }] })) as never)
  on('tool.call', (_, e) => {
    if (String(e.tool) === ARCHIVE_TOOL) return { result: {}, text: random.pick(['', 'Archived', ...SECRET_SHAPES]) } as never
    const launched = random.below(3) === 0 ? { status: 'async_launched', agentId: 'helper-1' } : {}
    const answer = { result: { ...launched, task: { id: String(random.below(5)), subject: anyText(random) } }, text: anyText(random), isError: random.below(5) === 0 }
    return answer as never
  })
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('turn.abort' as never, (() => ({ value: undefined })) as never)
  on('turn.complete', () => ({ text: '' }))
  on('session.start', () => ({ cwd: '/work' }))
  on('agent.spawn', () => ({ model: 'haiku', agentId: random.pick([undefined, 'helper-1', 'stranger']) }) as never)
  on('classic.Stop' as never, (() => ({})) as never)
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)
    return <Box />
  })
  return world
}

const AGENTS = [undefined, undefined, undefined, 'helper-1', 'stranger']

function anyCall(random: Random): Record<string, unknown> {
  const agentId = random.pick(AGENTS)
  const shapes: Record<string, unknown>[] = [
    { tool: 'Bash', command: anyText(random), description: anyText(random) },
    { tool: 'Read', file_path: random.pick(['/work/src/a.ts', '', anyText(random)]) },
    { tool: 'Agent', description: anyText(random), prompt: anyText(random) },
    { tool: 'TodoWrite', todos: Array.from({ length: random.below(12) }, () => ({ content: anyText(random), status: status(random), activeForm: '' })) },
    { tool: 'TodoWrite', todos: random.pick([null, 'all', [null], [{}], [7]]) },
    { tool: 'TaskCreate', subject: anyText(random), description: '' },
    { tool: 'TaskUpdate', taskId: String(random.below(8)), status: status(random), subject: anyText(random) },
    { tool: 'mcp__ccd_turn__update_plan', items: [{ content: anyText(random), status: status(random) }] },
    { tool: 'mcp__ccd_turn__update_plan', advance: true, done: [-1, 0, 99, 'two'], start: random.pick([-5, 0, 2, 1e9]) },
    { tool: 'AskUserQuestion', questions: random.pick([[{ question: anyText(random) }], [], null, [{}]]) },
    { tool: 'mcp__made_up__thing', anything: anyText(random) },
  ]
  return { ...random.pick(shapes), tool_use_id: `call-${random.below(12)}`, ...(agentId ? { agentId } : {}) }
}

async function anyEvent($: Engine, random: Random): Promise<void> {
  const choice = random.below(13)
  if (choice === 0) await $.prompt.submit({ text: anyText(random), wait: false, origin: { kind: random.pick(['composer', 'task-notification', 'peer']) } } as never)
  else if (choice === 1) await $.turn.start({ text: '', turnId: 't' })
  else if (choice <= 3) {
    const agentId = random.pick(AGENTS)
    await $.turn.complete({ answer: anyText(random), reason: random.pick(['answer', 'answer', 'aborted', 'error']), turnId: 't', durationMs: 1, isAborted: false, ...(agentId ? { agentId } : {}) } as never)
  } else if (choice === 4) await $.session.append({ door: 'response', origin: { kind: 'model', model: 'm' }, uuid: `u${random.below(1e6)}`, message: { type: 'assistant', role: 'assistant', content: [{ type: 'text', text: anyText(random) }] } } as never)
  else if (choice === 5) await $.session.start({ cwd: '/work', surface: 'terminal', isInteractive: true } as never)
  else if (choice === 6) {
    const tasks = Array.from({ length: random.below(4) }, () => ({ id: 'helper-1', type: random.pick(['shell', 'subagent', 'constructor']), status: 'running', description: anyText(random), command: anyText(random) }))
    await $.classic.Stop({ background_tasks: random.pick([undefined, tasks]), session_crons: [] } as never)
  } else if (choice === 7) {
    const parentAgentId = random.pick(AGENTS)
    await $.agent.spawn({
      tool_use_id: `call-${random.below(12)}`,
      prompt: anyText(random),
      description: anyText(random),
      subagentType: 'Explore',
      ...(parentAgentId ? { parentAgentId } : {}),
      ...(random.below(2) === 0 ? { resume: {} } : {}),
    } as never)
  } else await $.tool.call(anyCall(random) as never)
}

const isMoves = (node: unknown): boolean => typeof node === 'object' && node !== null && (node as Node).props?.['key'] === 'moves'

function stringsIn(node: unknown, skipMoves = false): string[] {
  if (typeof node === 'string') return node ? [node] : []
  if (Array.isArray(node)) return node.flatMap(child => stringsIn(child, skipMoves))
  if (typeof node !== 'object' || node === null) return []
  const held = node as Node
  if (skipMoves && isMoves(held)) return []
  return held.type === 'Button' ? [String(held.props?.['label'] ?? '')] : stringsIn(held.children ?? [], skipMoves)
}

function movesIn(node: unknown): string[] {
  if (Array.isArray(node)) return node.flatMap(movesIn)
  if (typeof node !== 'object' || node === null) return []
  const held = node as Node
  return isMoves(held) ? stringsIn(held) : movesIn(held.children ?? [])
}

const isHeadline = (line: string | undefined): boolean =>
  (Object.values(HEADLINES) as unknown[]).includes(line) || /^⏳ Waiting on: \S/.test(line ?? '') || /^⚠️ Stuck on: \S/.test(line ?? '')

for (const seed of SEEDS)
  test(`seed ${seed}: any run of events draws safely and keeps secrets off the screen, the saved state, the record and the small model`, async ($, on) => {
    const clock = mock.clock(on)
    const random = seeded(seed)
    const world = engine(on, random)
    const look = async (where: string): Promise<void> => {
      await clock.settle()
      const maxRows = FEWEST_ROWS + random.below(21)
      const props = { hasSurvey: false, isCollapsed: false, isWorking: random.below(3) === 0, maxRows, bodyColumns: 100, scroll: { offset: 0, bodyRows: maxRows }, view: {} }
      const ui = await $.ui.mount({ plugin: 'session-strip', component: 'AbovePrompt', surface: random.pick(SURFACES), props })
      const check = async (): Promise<void> => {
        const drawn = await ui.drawn()
        const all = stringsIn(drawn)
        const lines = stringsIn(drawn, true)
        const moves = movesIn(drawn)
        const held = Object.entries({ screen: all, saved: [...world.stored], record: journalOf(world), 'small model': world.asked })
        expect({ where, leaks: held.filter(([, kept]) => JSON.stringify(kept).includes(CANARY)).map(([place]) => place) }).toEqual({ where, leaks: [] })
        expect({ where, isHeadline: isHeadline(lines[0]), lines }).toEqual({ where, isHeadline: true, lines })
        expect({ where, spoiled: all.filter(line => SPOILED.test(line) || [...line].length > LONGEST_DRAWN) }).toEqual({ where, spoiled: [] })
        expect({ where, isFitting: lines.length <= maxRows, lines }).toEqual({ where, isFitting: true, lines })
        expect({ where, current: lines.filter(line => line.startsWith('▶')).length <= 1 }).toEqual({ where, current: true })
        expect({ where, currentMove: moves.filter(line => line === '▶').length <= 1 }).toEqual({ where, currentMove: true })
      }
      await check()
      for (const key of ['archive', 'continue', 'check', 'steer'] as const) {
        if (await ui.find({ key })) {
          await ui.press({ key })
          await check()
        }
      }
      await ui.unmount()
    }
    for (let at = 1; at <= EVENTS_PER_RUN; at += 1) {
      await anyEvent($, random)
      const journal = journalOf(world)
      const stuck = stuckOn(journal)
      if (stuck) {
        const failed = journal.actions.filter(action => action.ask === journal.ask && action.outcome === 'failed').length
        expect({ seed, at, isKnown: journal.actions.includes(stuck), outcome: stuck.outcome, isCurrentAsk: stuck.ask === journal.ask, isRepeated: failed >= 2 }).toEqual({ seed, at, isKnown: true, outcome: 'failed', isCurrentAsk: true, isRepeated: true })
      }
      expect({ seed, at, current: journal.steps.filter(step => step.status === 'in_progress').length <= 1 }).toEqual({ seed, at, current: true })
      if (at % EVENTS_PER_LOOK === 0) await look(`seed ${seed}, event ${at}`)
    }
  })
