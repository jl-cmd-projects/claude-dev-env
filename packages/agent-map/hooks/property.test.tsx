import type { On } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import type { Engine } from 'claude-code/testing'

const SEEDS = [1, 7, 23, 99, 1234, 4321, 8675, 31337, 65535, 271828, 314159, 602214]
const EVENTS_PER_RUN = 60
const LONGEST_DRAWN = 220
const CANARY = 'hunter2FAKE'
const CHAT_MARKERS = ['zorblax', 'quimby', 'flurgen', 'snorkel9']
const CHAT_OPENERS = ['ugh', 'hmm honestly', 'it is so', 'why is it', 'i think this is', 'this looks', 'nah, too', 'lol what a', 'you were', 'my cat says']
const BARE = /^(?:[^\p{L}]*)(?:reading|building|testing|changing|working|looking around|making changes|running commands|helpers? (?:at work|on|is working|are working)|a helper is working|finishing up|checking|thinking|starting|finishing|helpers?)\.?$/iu
const SURFACES = ['desktop', 'terminal', 'vscode', 'mobile'] as const
const BAND_PROPS = { hasSurvey: false, isCollapsed: false, isWorking: true, maxRows: 24, bodyColumns: 100, scroll: { offset: 0, bodyRows: 24 }, view: {} }

type Node = { type?: string; props?: Record<string, unknown>; children?: unknown[]; key?: string }
type Random = { below: (limit: number) => number; pick: <T>(held: readonly T[]) => T }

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
const NOISE = ['', ' ', '\u0000', '‮gnp.txt', '🚀'.repeat(200), '頁面'.repeat(300), 'word '.repeat(2000), '<svg onload=x>', '{"a":', 'x'.repeat(9000), 'line\none\r\ntwo', '../../etc', 'Rebuild the page', 'Fix the sign in bug', 'README', 'MARK1 fails']

const anyText = (random: Random): string => (random.below(3) === 0 ? random.pick(SECRET_SHAPES) : random.pick(NOISE))
const chat = (random: Random): string => `${random.pick(CHAT_OPENERS)} ${random.pick(CHAT_MARKERS)} ${random.pick(CHAT_MARKERS)}`
const status = (random: Random): string => random.pick(['pending', 'in_progress', 'completed', 'deleted', 'nonsense', ''])

const modelReply = (random: Random): string =>
  random.pick([
    'not json at all',
    '',
    '{"adds":5,"moves":"all","now":null,"steps":[null],"learned":[],"group":{}}',
    JSON.stringify({ adds: anyText(random), moves: [{ label: anyText(random), steps: [1, 1, 99, -1] }], now: anyText(random), steps: [{ number: 1, label: anyText(random) }], learned: anyText(random), group: anyText(random), isNewGroup: random.below(2) === 0 }),
  ])

function engine(on: On, random: Random): void {
  let spawned = 0
  on('tool.call', () => {
    const outcome = random.below(5)
    if (outcome === 0) return { result: {}, text: anyText(random), isError: true } as never
    return { result: { task: { id: String(random.below(5)), subject: anyText(random) } }, text: anyText(random) } as never
  })
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('turn.complete', () => ({ text: '' }))
  on('session.state', (_, e) => ({ status: e.status }))
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('classic.Stop', () => ({}) as never)
  on('agent.spawn', () => ({ model: 'm', agentId: `helper-${(spawned += 1) % 4}` }))
  on('model.complete', () => ({ value: { isAnswered: random.below(4) !== 0, text: modelReply(random), usage: {} } }) as never)
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)
    return <Box />
  })
}

const AGENTS = [undefined, undefined, undefined, 'helper-1', 'helper-2', 'stranger']

function anyCall(random: Random): Record<string, unknown> {
  const agentId = random.pick(AGENTS)
  const id = `call-${random.below(12)}`
  const shapes: Record<string, unknown>[] = [
    { tool: 'Bash', command: anyText(random), description: anyText(random) },
    { tool: 'Read', file_path: random.pick(['/work/src/a.ts', '/work/README.md', '', anyText(random)]) },
    { tool: 'Edit', file_path: '/work/src/a.ts', old_string: 'a', new_string: anyText(random) },
    { tool: 'Agent', description: random.pick(['', anyText(random)]), prompt: anyText(random) },
    { tool: 'TodoWrite', todos: Array.from({ length: random.below(12) }, () => ({ content: anyText(random), status: status(random), activeForm: '' })) },
    { tool: 'TodoWrite', todos: random.pick([null, 'all', [null], [{}], [7]]) },
    { tool: 'TaskCreate', subject: anyText(random), description: '' },
    { tool: 'TaskUpdate', taskId: String(random.below(8)), status: status(random), subject: anyText(random) },
    { tool: 'mcp__ccd_turn__update_plan', items: [{ content: anyText(random), status: status(random) }] },
    { tool: 'mcp__ccd_turn__update_plan', advance: true, done: [-1, 0, 99, 'two'], start: random.pick([-5, 0, 2, 1e9]) },
    { tool: 'AskUserQuestion', questions: random.pick([[{ question: anyText(random) }], [], null, [{}]]) },
    { tool: 'mcp__made_up__thing', anything: anyText(random) },
  ]
  return { ...random.pick(shapes), tool_use_id: id, ...(agentId ? { agentId } : {}) }
}

async function anyEvent($: Engine, random: Random, used: string[]): Promise<void> {
  const choice = random.below(12)
  if (choice === 0) {
    const text = random.below(2) === 0 ? chat(random) : anyText(random)
    await $.prompt.submit({ text, wait: false, origin: { kind: random.pick(['composer', 'composer', 'task-notification', 'peer']) } } as never)
  } else if (choice === 1) await $.turn.start({ text: '', turnId: 't' })
  else if (choice === 2) {
    const agentId = random.pick(AGENTS)
    await $.turn.complete({ answer: anyText(random), reason: random.pick(['answer', 'answer', 'interrupted', 'error']), turnId: 't', durationMs: 1, isAborted: false, ...(agentId ? { agentId } : {}) } as never)
  } else if (choice === 3) await $.session.state({ status: random.pick(['waiting', 'running', 'idle']), waitingFor: random.pick(['permission prompt', 'input needed', 'other', undefined]) } as never)
  else if (choice === 4) await $.session.append({ door: 'response', origin: { kind: 'model', model: 'm' }, uuid: `u${random.below(1e6)}`, message: { type: 'assistant', role: 'assistant', content: [{ type: 'text', text: anyText(random) }] } } as never)
  else if (choice === 5) await $.agent.spawn({ tool_use_id: `call-${random.below(12)}`, prompt: 'x', description: random.pick(['', anyText(random)]), subagentType: 'Explore' } as never)
  else if (choice === 6) await $.classic.Stop({ hook_event_name: 'Stop', background_tasks: random.pick([undefined, [], [{ id: 'helper-1', type: 'subagent', status: 'running', description: anyText(random) }]]) } as never)
  else {
    const input = anyCall(random)
    used.push(String(input['tool']))
    await $.tool.call(input as never).catch(() => undefined)
    if (random.below(6) === 0) await $.tool.call(input as never).catch(() => undefined)
  }
}

const nodes = (node: unknown, found: Node[] = []): Node[] => {
  if (Array.isArray(node)) node.forEach(each => nodes(each, found))
  else if (typeof node === 'object' && node !== null) {
    found.push(node as Node)
    nodes((node as Node).children ?? [], found)
  }
  return found
}
const written = (node: unknown): string => {
  if (typeof node === 'string') return node
  if (Array.isArray(node)) return node.map(written).join(' ')
  const held = node as Node
  if (typeof node !== 'object' || node === null || held.type === 'Svg') return ''
  return held.type === 'Button' && !held.children?.length ? String(held.props?.['label'] ?? '') : written(held.children ?? [])
}

type Seen = { headlines: string[]; moves: string[]; steps: string[]; strings: string[]; currentByMoveOpen: number[]; trees: string }

async function everythingDrawn($: Engine, surface: (typeof SURFACES)[number], isWorking: boolean, columns: number): Promise<Seen> {
  const base = { plugin: 'agent-map', component: 'AbovePrompt', surface, props: { ...BAND_PROPS, isWorking, bodyColumns: columns } } as const
  const ui = await $.ui.mount(base)
  const seen: Seen = { headlines: [], moves: [], steps: [], strings: [], currentByMoveOpen: [], trees: '' }
  const look = async (): Promise<Node[]> => {
    const held = nodes(await ui.drawn())
    seen.trees += JSON.stringify(await ui.drawn())
    for (const node of held) {
      if (node.type === 'Text' && node.props?.['size'] === 'title') seen.headlines.push(written(node))
      for (const child of node.children ?? []) if (typeof child === 'string') seen.strings.push(child)
      if (typeof node.props?.['label'] === 'string') seen.strings.push(node.props['label'])
    }
    return held
  }
  const keys = (held: Node[], prefix: string) => [...new Set(held.filter(node => node.type === 'Button').map(node => String(node.key ?? node.props?.['key'] ?? '')).filter(key => key.startsWith(prefix)))]
  const press = async (key: string): Promise<Node[] | null> => {
    if (!(await ui.find({ key }))) return null
    await ui.press({ key })
    return look()
  }
  const first = await look()
  for (const node of first) if (String(node.key ?? node.props?.['key'] ?? '').startsWith('move:')) seen.moves.push(String(node.props?.['label'] ?? written(node)))
  for (const move of keys(first, 'move:')) {
    const open = await press(move)
    if (!open) continue
    for (const step of keys(open, 'step:')) {
      const held = open.find(node => (node.key ?? node.props?.['key']) === step)!
      seen.steps.push(String(held.props?.['label'] ?? written(held)))
      const inside = await press(step)
      if (!inside) continue
      for (const part of keys(inside, 'part:')) await press(part)
    }
    for (const bead of keys(nodes(await ui.drawn()), 'bead:')) await press(bead)
    if (await ui.find({ key: 'all-steps' })) await ui.press({ key: 'all-steps' })
  }
  if (await ui.find({ key: 'needs' })) await press('needs')
  if (await ui.find({ key: 'all-steps' })) await ui.press({ key: 'all-steps' })
  await ui.unmount()
  return seen
}

for (const seed of SEEDS)
  test(`seed ${seed}: any run of events draws safely, keeps secrets out, names its work and never pastes chat`, async ($, on) => {
    const clock = mock.clock(on)
    const random = seeded(seed)
    engine(on, random)
    const used: string[] = []
    for (let at = 0; at < EVENTS_PER_RUN; at += 1) {
      await anyEvent($, random, used)
      if (random.below(5) === 0) await clock.advance(random.pick([1_500, 11_000, 61_000]))
      if (at % 12 !== 11) continue
      await clock.settle()
      const surface = random.pick(SURFACES)
      const seen = await everythingDrawn($, surface, random.below(2) === 0, random.pick([1, 20, 71, 72, 100, 240]))
      const where = `seed ${seed}, event ${at}, ${surface}`
      expect({ where, leaked: seen.trees.includes(CANARY) }).toEqual({ where, leaked: false })
      expect({ where, long: seen.strings.filter(text => [...text].length > LONGEST_DRAWN) }).toEqual({ where, long: [] })
      const bare = [...seen.headlines, ...seen.moves, ...seen.steps].filter(text => BARE.test(text.trim()))
      expect({ where, bare }).toEqual({ where, bare: [] })
      const pasted = [...seen.headlines, ...seen.moves].filter(text => CHAT_MARKERS.some(marker => text.toLowerCase().includes(marker)))
      expect({ where, pasted }).toEqual({ where, pasted: [] })
      expect({ where, current: seen.steps.filter(text => text.startsWith('▶')).length <= 1 }).toEqual({ where, current: true })
    }
  })

test('a request keeps the capitals of a name it opens with', async ($, on) => {
  mock.clock(on)
  engine(on, seeded(5))
  await $.prompt.submit({ text: 'Fix README links for new people', wait: false, origin: { kind: 'composer' } } as never)
  await $.tool.call({ tool: 'TodoWrite', todos: [{ content: 'MARK1 check', status: 'pending', activeForm: '' }] } as never)
  await $.prompt.submit({ text: 'MARK1 rename the folder', wait: false, origin: { kind: 'composer' } } as never)
  const ui = await $.ui.mount({ plugin: 'agent-map', component: 'AbovePrompt', surface: 'desktop', props: BAND_PROPS })
  expect(JSON.stringify(await ui.drawn())).not.toMatch(/mARK|rEADME/)
  await ui.unmount()
})
