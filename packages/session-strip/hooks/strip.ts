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
const CREDENTIAL_WORD = /password|passwd|passphrase|passcode|pswd|pwd|sshpass|secret|token|credential|cookie|bearer|authorization|\b(?:pass|pin|otp|auth|key|apikey|pw|cred)s?\b/i
const LOGS_IN = /\blogin\b|:\/\/[^\s/]*@/i
const SHELL_BREAK = /[\s;|&<>()[\]{},"']+/
const FILE_PATH = /^(?![^]*[:@])(?:[\w-]*\.{0,2}\/)*[\w-]+(?:\.[\w-]+)*\.(?:py|mjs|cjs|js|jsx|ts|tsx|sh|rb|go|rs|java|json|md|toml|yaml|yml|html|css|sql)$/
const SHORT_FLAG = /^-[^-]/
const LONG_FLAG = /^--[^=]*=?/
const SIGNS_IN = /\b(?:log|sign)(?:s|ed|ing|ged|ned)?[ -]?in\b|\bcode\b(?=\D*\d)/i
const WORD_PART = String.raw`(?:\p{Lu}?\p{Ll}{1,16}|\p{Lu}{1,6}|(?:\p{Lu}\p{Ll}{2,8}){2,3})`
const PLAIN_TOKEN = new RegExp(String.raw`^[("]*(?:${WORD_PART}(?:['’/-]${WORD_PART})*\/?|#?\d{1,5}|(?=\p{L}*\d)[\p{L}\d]{2,4}|[&+–—-])?[)",.;!?…]*$`, 'u')
const TOKEN_LIMIT = 24
const SHARED_WORD = 8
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

const isPlain = (said: string): boolean =>
  said.length <= DESCRIPTION_LIMIT && /[\p{L}\p{N}]/u.test(said) && !CREDENTIAL_WORD.test(said) && !SIGNS_IN.test(said) && said.split(/\s+/).every(token => token.length <= TOKEN_LIMIT && PLAIN_TOKEN.test(token))

const partsOf = (said: string): string[] => said.match(/[\p{L}\p{N}]+/gu) ?? []

const wordsOf = (said: string): string => ` ${partsOf(said.toLowerCase()).join(' ')} `

function repeatsArgument(said: string, command: string): boolean {
  const [program = '', ...rest] = command.split(SHELL_BREAK).filter(Boolean)
  const args = program.includes('=') ? [program, ...rest] : rest
  const passed = new Set(args.flatMap(token => (FILE_PATH.test(token) ? [token] : partsOf(token.replace(LONG_FLAG, '')))).flatMap(part => [part, part.length > 3 ? part.toLowerCase() : part]))
  const attached = args.filter(token => SHORT_FLAG.test(token)).map(token => token.slice(2).toLowerCase())
  const named = said.split(/\s+/).filter(token => FILE_PATH.test(token))
  return [...named, ...partsOf(said)].some((word, at) => {
    const lower = word.toLowerCase()
    const isAttached = attached.some(value => value === lower || ((lower.length > 2 || /\d/.test(lower)) && value.endsWith(lower)))
    return passed.has(word) || ((at !== named.length || lower.length > 3) && passed.has(lower)) || isAttached
  })
}

function isFromCommand(said: string, command: string): boolean {
  const [ofSaid, ofCommand] = [wordsOf(said), wordsOf(command)]
  if (ofCommand.trim() === '') return false
  if (CREDENTIAL_WORD.test(ofCommand) || LOGS_IN.test(command)) return true
  const hasLongWord = partsOf(ofSaid).some(word => word.length >= SHARED_WORD && ofCommand.includes(word))
  return ofCommand.includes(ofSaid) || hasLongWord || repeatsArgument(said, command)
}

function taskName(task: unknown): string {
  const { description, command, type } = record(task)
  const said = text(description)
  const isSafe = isPlain(said) && !isFromCommand(said, text(command))
  const kind = text(type)
  return (isSafe ? clean(said, NAME_LIMIT) : '') || (Object.hasOwn(TASK_WORDS, kind) ? TASK_WORDS[kind]! : OTHER_TASK)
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
