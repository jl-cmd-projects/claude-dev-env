import type { State, Status, Step } from '../types'

export type Line = { text: string; tone: 'headline' | 'ask' | 'current' | 'step' }
export type Listed = { content: string; status: string }

export type Event =
  | { kind: 'listed'; items: readonly Listed[] }
  | { kind: 'moved'; advance: boolean; done: readonly number[]; start: number }
  | { kind: 'created'; id: string; content: string }
  | { kind: 'changed'; id: string; content: string; status: string }
  | { kind: 'asked'; question: string }
  | { kind: 'answered' }
  | { kind: 'replied' }
  | { kind: 'started' }
  | { kind: 'finished'; answer: string; reason: string }
  | { kind: 'waiting'; count: number; on?: string }
  | { kind: 'judged'; outcome: Verdict }

export type Verdict = 'left' | 'unknown' | 'done'
export type ToolCall = { tool?: unknown; agentId?: unknown } & Record<string, unknown>

export type OldState = { steps: readonly Step[]; ask: string; isStopped: boolean }

export const EMPTY: State = { steps: [], ask: '', waits: 0, outcome: 'none' }
export const HEADLINES = {
  needs: '✋ I need you',
  working: '⚙️ I am working',
  waiting: '⏳ Waiting on: a background task',
  left: '⏸️ Not done. Work is left',
  stopped: '⏹️ I stopped before finishing',
  checking: '👀 Checking whether I am done',
  unknown: '❔ I stopped. I could not tell whether I am done',
  none: '💬 Ready for your message',
  done: '✅ Fully done. Nothing is left',
} as const

const TEXT_LIMIT = 100
const NAME_LIMIT = 36
const NAMES_SHOWN = 2
const SCHEDULED = 'a scheduled check'
const DESCRIPTION_LIMIT = 200
const KNOWN_WORDS = new Set(`
a about after again against agent all also an and another any api app are artifact as asset at audit back backend background badge band bar base batch
be been before begin behavior benchmark board body both box branch browser budget bug build building builds built bundle button by cache call can card
cart case catalog change changes chaos chart check checked checkout checks chunk ci claude clean cleanup clear client clone close command commit
compare compile complete component config confirm connect container content context convert copy coverage crash create css current cycle daemon
dashboard data database db debug deploy design desktop desktops dev diff directory dist doc docs does done download draft drive e2e edge edit eight
email end ends engine ensure entry env error errors eval event every example export extension fail failed failing failure fast feature fetch field
file files filter find finish finished finishes first five fix fixture flag flaky flow folder font for form format four frame from front frontend full
function fuzz gate generate get git github green group guard harness has have head health helper helpers hook hooks host html icon id if image images
import in index info inspect install instance integration into is it its job jobs json keep kill last latest launch layout level library limit line
link lint list listener live load local lock logs long look loop machine main make manifest map mark markdown match matrix media memory menu merge
merged merges message method metrics migration migrations minute minutes mirror missing mobile mock mod mode model module monitor more mutation name
native network new next night nine no node not note nothing number of off old on once one only onto open option order other out output over own
package packages page pages pair panel parallel parity parse parser pass passes passing patch path pattern pause pending per perf phone phones photo
picture pipeline plan platform playtest plugin point policy poll port post pr pre prepare press preview probe process product production profile
progress project proof property prove publish pull push python quality query queue quick random range rate rc re read ready rebase rebuild receipt
record recorded recover reference refresh regression release reload remote remove render repeat replay report repository request required rerun reset
resize resolve response rest restart result results resume retry return reuse review reviewer reviews ring route row rows rule rules run runner
running runs s sample save scan scenario scene schedule schema scope screen screenshot script scripts search second seconds section seed seen select
send sequence serve server service session set setup seven shape shard share shell shim ship shop show side site six size slice slow small smoke
snapshot sort source spec split stack stage staging start started starts state static status step steps stop storage store stream stress strip style
subagent submit suite summary support sure sweep switch sync system table tag tail target task tasks team template ten terminal test testing tests
text than that the their them theme then these this thread three time timeout to tool tools top total trace tracked transcript tree trial trigger
triggers trim try turn two type types ui under unit until up update upload url use used user using valid validate validation value verdict verify
version via video view wait waiting waits warm watch watcher watching web when where which while whole widget will window with without work worker
workflow workspace write zero
`.split(/\s+/).filter(Boolean))
const TEST_COMMAND = /^(?:(?:python3? -m )?pytest|node(?: --[a-z-]+(?:=\d+)?)*? --test|npm(?: run)? test|(?:npx )?(?:vitest|jest)(?: run)?|go test|cargo test)(?= |$)/
const TEST_ARGUMENT = /^(?:-[qvx]+|--[a-z-]+(?:=\d+)?|(?:[\w-]+\/)*[\w-]+(?:\.[\w-]+)*)$/
const TEST_FILE = /^(?:[\w-]+\/)*([\w.-]*(?:test|spec)[\w.-]*\.(?:py|mjs|js|jsx|ts|tsx|rb|go|rs))$/
const AROUND_WORD = /^[("]+|[)",.;:!?…]+$/g
const JOINERS = /^[&+–—-]?$/
const SHORT_NUMBER = /^\d{1,2}$/
const DIGIT_LIMIT = 2
const QUOTING = /["'\\]/g
const CREDENTIAL_COMMAND = /password|passwd|passphrase|passcode|pswd|pwd|sshpass|secret|token|credential|cookie|bearer|auth|apikey|login|@|(?<![a-z])(?:pass|pin|otp|key|pw|cred)s?(?![a-z])/i
const PASSWORD_FLAG = /(?:^|\s)(?:-[a-z]*?[paukw]|--(?:user|pw|pass))/i
const PASSED_VALUE = /(?:(?<=(?:^|\s)-[^\s=]*(?:=|\s))(?!-)|(?<=\w=))[^\s]+|(?<=(?:^|\s)-[A-Za-z])[^\s=-][^\s=]*/g
const TASK_WORDS: Record<string, string> = { shell: 'a command', subagent: 'a helper', monitor: 'a watcher', workflow: 'a workflow', teammate: 'a teammate' }
const OTHER_TASK = 'a background task'
const MARKS: Record<Status, string> = { completed: '✓', in_progress: '▶', pending: '○' }
const URGENCY: Record<Status, number> = { completed: 0, pending: 1, in_progress: 2 }

export function clean(said: unknown, limit: number = TEXT_LIMIT): string {
  if (typeof said !== 'string') return ''
  const points = [...said.replace(/[\s\u0085]+/g, ' ').trim()]
  return points.length > limit ? `${points.slice(0, limit - 1).join('').trimEnd()}…` : points.join('')
}

const isStatus = (value: unknown): value is Status => value === 'pending' || value === 'in_progress' || value === 'completed'

function onlyCurrent(steps: readonly Step[], currentId: string | undefined): Step[] {
  const kept = currentId ?? steps.find(step => step.status === 'in_progress')?.id
  return steps.map(step => (step.status === 'in_progress' && step.id !== kept ? { ...step, status: 'pending' } : step))
}

function listed(items: readonly Listed[]): Step[] {
  const steps = items.map((item, index): Step => ({ id: String(index + 1), content: clean(item.content), status: isStatus(item.status) ? item.status : 'pending' }))
  return onlyCurrent(
    steps.map((step, index) => (items[index]?.status === 'deleted' ? { ...step, content: '' } : step)),
    undefined,
  )
}

function moved(steps: readonly Step[], event: Extract<Event, { kind: 'moved' }>): Step[] {
  const finished = steps.map((step, index): Step =>
    event.done.includes(index + 1) || (event.advance && step.status === 'in_progress') ? { ...step, status: 'completed' } : step,
  )
  const named = finished[event.start - 1]
  const chosen = named?.content ? named : event.advance ? finished.find(step => step.content && step.status === 'pending') : undefined
  if (!chosen) return finished
  return onlyCurrent(
    finished.map(step => (step === chosen ? { ...step, status: 'in_progress' } : step)),
    chosen.id,
  )
}

function changed(steps: readonly Step[], event: Extract<Event, { kind: 'changed' }>): Step[] {
  if (event.status === 'deleted') return steps.filter(step => step.id !== event.id)
  const next = steps.map(step =>
    step.id === event.id && (step.content || clean(event.content))
      ? { ...step, content: clean(event.content) || step.content, status: isStatus(event.status) ? event.status : step.status }
      : step,
  )
  return onlyCurrent(next, event.status === 'in_progress' && next.some(step => step.id === event.id && step.content) ? event.id : undefined)
}

const unfinished = (steps: readonly Step[]): Step[] => steps.filter(step => step.content && step.status !== 'completed')

function isOnLastStep(steps: readonly Step[]): boolean {
  const rest = unfinished(steps)
  return rest.length === 1 && rest[0]!.status === 'in_progress'
}

const checkedOff = (steps: readonly Step[]): readonly Step[] =>
  isOnLastStep(steps) ? steps.map(step => (step.status === 'in_progress' ? { ...step, status: 'completed' } : step)) : steps

const CLOSING_LINES = 5
const FENCED = /```[\s\S]*?```/g
const ASKS = /[?？](?=$|[^A-Za-z0-9=&\/#%-])/

export function questionIn(answer: string): string {
  const lines = answer.replace(FENCED, '').split('\n').map(line => line.replace(/[*`]/g, '').trim()).filter(Boolean)
  return clean(lines.slice(-CLOSING_LINES).findLast(line => ASKS.test(line)) ?? '')
}

export function reduce(state: State, event: Event): State {
  switch (event.kind) {
    case 'listed':
      return { ...state, steps: listed(event.items) }
    case 'moved':
      return { ...state, steps: moved(state.steps, event) }
    case 'created':
      if (state.steps.some(step => step.id === event.id)) return state
      return { ...state, steps: [...state.steps, { id: event.id, content: clean(event.content), status: 'pending' }] }
    case 'changed':
      return { ...state, steps: changed(state.steps, event) }
    case 'asked':
      return { ...state, ask: clean(event.question) || state.ask }
    case 'answered':
    case 'replied':
      return { ...state, ask: '' }
    case 'started':
      return { ...state, waits: 0, waitingOn: '', outcome: 'none' }
    case 'finished':
      return { ...state, ask: questionIn(event.answer) || state.ask, outcome: event.reason === 'answer' ? 'checking' : 'stopped' }
    case 'waiting':
      return { ...state, waits: event.count, waitingOn: event.on ?? '', outcome: state.outcome }
    case 'judged':
      if (state.outcome !== 'checking') return state
      return { ...state, steps: event.outcome === 'done' ? checkedOff(state.steps) : state.steps, outcome: event.outcome }
  }
}

function shownSteps(steps: readonly Step[]): Step[] {
  const byContent = new Map<string, Step>()
  for (const step of steps) {
    const seen = byContent.get(step.content)
    if (step.content && (!seen || URGENCY[step.status] > URGENCY[seen.status])) byContent.set(step.content, step)
  }
  return [...byContent.values()]
}

const stepLine = (step: Step): Line => ({ text: `${MARKS[step.status]} ${step.content}`, tone: step.status === 'in_progress' ? 'current' : 'step' })

function fitted(steps: readonly Step[], room: number): Line[] {
  if (steps.length <= room) return steps.map(stepLine)
  if (room <= 0) return []
  const current = Math.max(0, steps.findIndex(step => step.status === 'in_progress'))
  if (room === 1) return [stepLine(steps[current]!)]
  const size = room - 1
  const from = Math.min(current, steps.length - size)
  return [...steps.slice(from, from + size).map(stepLine), { text: `+${steps.length - size} more`, tone: 'step' }]
}

export const carried = (old: State | OldState): State | null =>
  'isStopped' in old ? { steps: old.steps, ask: old.ask, waits: 0, outcome: old.isStopped ? 'stopped' : 'unknown' } : null

export function standing(state: State, isWorking: boolean): keyof typeof HEADLINES {
  if (state.ask) return 'needs'
  if (isWorking) return 'working'
  if (state.outcome === 'stopped') return 'stopped'
  if (state.waits > 0) return 'waiting'
  const isUndecided = state.outcome === 'checking' || state.outcome === 'unknown'
  if (unfinished(state.steps).length > 0 && !(isUndecided && isOnLastStep(state.steps))) return 'left'
  return state.outcome
}

export const FINISHED = 'everything the person asked for is finished, and nothing is left to do, merge, run, check or wait for'
export const LEFT = 'some work is unfinished, still running, waiting, blocked, unmerged or planned for later'

export const verdictFrom = (label: string | undefined): Verdict => (label === FINISHED ? 'done' : label === LEFT ? 'left' : 'unknown')

function headline(state: State, isWorking: boolean): string {
  const now = standing(state, isWorking)
  return now === 'waiting' && state.waitingOn ? `⏳ Waiting on: ${state.waitingOn}` : HEADLINES[now]
}

export function view(state: State, isWorking: boolean, maxRows: number): Line[] {
  const steps = shownSteps(state.steps)
  const top: Line[] = [{ text: headline(state, isWorking), tone: 'headline' }]
  if (state.ask) top.push({ text: `→ ${state.ask}`, tone: 'ask' })
  return [...top, ...fitted(steps, Math.max(2, maxRows) - top.length)]
}

export const waitsIn = (stop: { background_tasks?: unknown; session_crons?: unknown }): number =>
  [stop.background_tasks, stop.session_crons].reduce<number>((count, list) => count + (Array.isArray(list) ? list.length : 0), 0)

const record = (value: unknown): Record<string, unknown> => (typeof value === 'object' && value !== null ? (value as Record<string, unknown>) : {})

const listedFrom = (value: unknown): Listed[] =>
  (Array.isArray(value) ? value : []).map(item => ({ content: String(record(item)['content'] ?? ''), status: String(record(item)['status'] ?? '') }))

const text = (value: unknown): string => (typeof value === 'string' ? value : '')

const listOf = (held: unknown): unknown[] => (Array.isArray(held) ? held : [])

function testFileWords(command: string): string[] {
  const start = TEST_COMMAND.exec(command)?.[0]
  if (start === undefined) return []
  const args = command.slice(start.length).split(' ').filter(Boolean)
  if (!args.every(token => TEST_ARGUMENT.test(token))) return []
  return args.flatMap(token => TEST_FILE.exec(token)?.[1]?.toLowerCase().split(/[._-]/) ?? [])
}

function isDoubtful(said: string, command: string): boolean {
  const bare = command.replace(QUOTING, '').replace(/\s+/g, ' ')
  if (CREDENTIAL_COMMAND.test(bare) || PASSWORD_FLAG.test(bare)) return true
  const passed = new Set((bare.match(PASSED_VALUE) ?? []).join(' ').toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(Boolean))
  return said.toLowerCase().split(/[^\p{L}\p{N}]+/u).some(word => passed.has(word))
}

function isKnown(said: string, command: string): boolean {
  if (said.length > DESCRIPTION_LIMIT || !/[\p{L}\p{N}]/u.test(said)) return false
  if ((said.match(/\p{N}/gu)?.length ?? 0) > DIGIT_LIMIT || isDoubtful(said, command)) return false
  const fromFiles = new Set(testFileWords(command))
  return said.trim().split(/\s+/).every(token => {
    const core = token.replace(AROUND_WORD, '')
    if (JOINERS.test(core)) return true
    return core.replace(/\/$/, '').split(/[-/]/).every(piece => KNOWN_WORDS.has(piece.toLowerCase()) || fromFiles.has(piece.toLowerCase()) || SHORT_NUMBER.test(piece))
  })
}

function taskName(task: unknown): string {
  const { description, command, type } = record(task)
  const said = text(description)
  const kind = text(type)
  return (isKnown(said, text(command)) ? clean(said, NAME_LIMIT) : '') || (Object.hasOwn(TASK_WORDS, kind) ? TASK_WORDS[kind]! : OTHER_TASK)
}

export function waitingOn(stop: { background_tasks?: unknown; session_crons?: unknown }): string {
  const all = [...listOf(stop.background_tasks).map(taskName), ...listOf(stop.session_crons).map(() => SCHEDULED)]
  const shown = [...new Set(all)].slice(0, NAMES_SHOWN)
  const more = all.length > shown.length ? ` +${all.length - shown.length} more` : ''
  return `${shown.join(' · ')}${more}`
}

export function questionAsked(call: ToolCall): string {
  if (call.agentId !== undefined || call.tool !== 'AskUserQuestion') return ''
  const questions = call['questions']
  return clean(record(Array.isArray(questions) ? questions[0] : undefined)['question'])
}

export function taskEvent(call: ToolCall, result: unknown): Event | null {
  const tool = text(call.tool)
  if (call.agentId !== undefined) return null
  if (tool.endsWith('__update_plan')) {
    if (Array.isArray(call['items'])) return { kind: 'listed', items: listedFrom(call['items']) }
    const done = call['done']
    return {
      kind: 'moved',
      advance: call['advance'] === true,
      done: Array.isArray(done) ? done.filter((position): position is number => typeof position === 'number') : [],
      start: typeof call['start'] === 'number' ? call['start'] : 0,
    }
  }
  if (tool === 'TodoWrite') return { kind: 'listed', items: listedFrom(call['todos']) }
  if (tool === 'TaskUpdate') return { kind: 'changed', id: text(call['taskId']), content: text(call['subject']), status: text(call['status']) }
  if (tool === 'TaskCreate') {
    const task = record(record(result)['task'])
    return typeof task['id'] === 'string' ? { kind: 'created', id: task['id'], content: text(task['subject']) } : null
  }
  return null
}

const AUTOMATED_ORIGINS = ['task-notification', 'scheduled-trigger', 'peer', 'peer-send-message', 'plugin']

export const isFromPerson = (originKind: unknown): boolean => !AUTOMATED_ORIGINS.includes(text(originKind))
