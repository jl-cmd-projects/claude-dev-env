import type { State, Status, Step } from '../types'
import { HIDDEN, closingPart, redact } from './redact.ts'
import { clip } from './text.ts'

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
const SCANNED = 400
const SECRET_LIKE = /(?<![a-z])(?:pin|pass|auth)(?![a-z])|password|passwd|passphrase|passcode|pwd|secret|token|credential|cookie|bearer|authorization|private[ _-]?key|api[ _-]?key|access[ _-]?key|:\/\/\S{0,200}@|:\/\/[^\s/:]{0,200}:(?!\d)|(?:^|\s)-(?:u|p)(?!\s)\S|(?:^|\s)--?user\b|(?:sshpass|mysql\w{0,8}|mariadb)\b.{0,200}\s-p|\s-u\s{1,8}\S{1,100}:|\b(?:sk|ghp|gho|ghs|github_pat|xox[abp]|AKIA)[-_A-Za-z0-9]{8}|(?=[A-Za-z0-9+_=]{0,19}\d)[A-Za-z0-9+_=]{20}|\w\s?=\s?\S/i
const TERMINAL_CODE = /(?:\u001b\[|\u009b)[0-?]*[ -/]*[@-~]|(?:\u001b\]|\u009d)[^\u0007\u001b\u009c]*(?:\u0007|\u001b\\|\u009c)?/g
const STRING_CODE = /(?:\u001bP|\u0090)[^\u001b\u009c]*|\u001b(?:[$-/]+[0-~]?|\\)/g
const WRAPPED_FOR_TMUX = /(?:\u001bP|\u0090)tmux;(?:[^\u001b\u0090\u009c]|\u001b\u001b)*(?:\u001b\\|\u009c|$)/g
const UNSEEN = /[\p{Cf}\x00-\x08\x0e-\x1f\x7f-\x84\x86-\x9f]/gu
const UNEVEN_SPACE = /[^\S ][\s\u0085]*|\u0085[\s\u0085]*| [\s\u0085]+/g
const TITLE_START = /\u001b\]|\u009d/g
const STRING_START = /\u001b[\]P]|[\u0090\u009d]/g
const NAME_BREAK = / · | \+\d+ more$/
const ONE_WORD = /^[\w.-]+$/
const OUTER_MARKS = /^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu
const TASK_WORDS: Record<string, string> = { shell: 'a command', subagent: 'a helper', monitor: 'a watcher', workflow: 'a workflow', teammate: 'a teammate' }
const OTHER_TASK = 'a background task'
const MARKS: Record<Status, string> = { completed: '✓', in_progress: '▶', pending: '○' }
const URGENCY: Record<Status, number> = { completed: 0, pending: 1, in_progress: 2 }

export const clean = (value: unknown): string => (typeof value === 'string' ? clip(redact(value), TEXT_LIMIT) : '')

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

export const isAllDone = (state: State): boolean => state.outcome === 'done' && unfinished(state.steps).length === 0

const CLOSING_LINES = 5
const FENCED = /```[\s\S]*?```/g
const ASKS = /[?？](?=$|[^A-Za-z0-9=&\/#%-])/

const writtenLines = (said: string): string[] => said.split('\n').map(line => line.replace(/[*`]/g, '').trim()).filter(Boolean)

export function questionIn(answer: string): string {
  const asked = writtenLines(answer.replace(FENCED, '')).slice(-CLOSING_LINES).findLast(line => ASKS.test(line))
  if (!asked) return ''
  const isShownAsWritten = writtenLines(closingPart(answer)).includes(redact(asked))
  return isShownAsWritten ? clean(asked) : HIDDEN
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

const HAS_A_MASK = /\[(?:hidden\]|h?i?d?d?e?n?…$)/

function shownSteps(steps: readonly Step[]): Step[] {
  const byName = new Map<string, Step>()
  for (const step of steps) {
    const name = HAS_A_MASK.test(step.content) ? `${HIDDEN} ${step.id}` : step.content
    const seen = byName.get(name)
    if (step.content && (!seen || URGENCY[step.status] > URGENCY[seen.status])) byName.set(name, step)
  }
  return [...byName.values()]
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
  'isStopped' in old ? hiddenAgain({ steps: old.steps, ask: old.ask, waits: 0, outcome: old.isStopped ? 'stopped' : 'unknown' }) : null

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

const visible = (said: string): string => said.replace(UNSEEN, '').replace(UNEVEN_SPACE, ' ').trim()
const uncoloured = (said: string): string => visible(said.replace(TERMINAL_CODE, ''))
const plain = (said: string): string => visible(said.replace(TERMINAL_CODE, '').replace(STRING_CODE, ''))
const unwrapped = (said: string): string => plain(said.replace(WRAPPED_FOR_TMUX, ''))
const readings = (said: string): string[] => [unwrapped(said), plain(said), uncoloured(said), visible(said)]
const looksSecret = (name: string): boolean => SECRET_LIKE.test(name) || redact(name) !== name

const safeName = (saved: string): string => (readings(saved).flatMap(reading => reading.split(NAME_BREAK)).some(looksSecret) ? '' : unwrapped(saved))

const MOST_REMEMBERED = 500

function remembered(make: (saved: string) => string): (saved: string) => string {
  const held = new Map<string, string>()
  return saved => {
    const before = held.get(saved)
    if (before !== undefined) return before
    if (held.size >= MOST_REMEMBERED) held.clear()
    const made = make(saved)
    held.set(saved, made)
    return made
  }
}

const cleanSaved = remembered(clean)
const nameSaved = remembered(safeName)

export const hiddenAgain = (state: State): State => ({
  ...state,
  steps: state.steps.map(step => ({ ...step, content: cleanSaved(step.content) })),
  ask: cleanSaved(state.ask),
  waitingOn: nameSaved(state.waitingOn ?? ''),
})

function headline(state: State, isWorking: boolean): string {
  const now = standing(state, isWorking)
  return now === 'waiting' && state.waitingOn ? `⏳ Waiting on: ${state.waitingOn}` : HEADLINES[now]
}

export function view(saved: State, isWorking: boolean, maxRows: number): Line[] {
  const state = hiddenAgain(saved)
  const steps = shownSteps(state.steps)
  const top: Line[] = [{ text: headline(state, isWorking), tone: 'headline' }]
  if (state.ask) top.push({ text: `→ ${state.ask}`, tone: 'ask' })
  return [...top, ...fitted(steps, Math.max(2, maxRows) - top.length)]
}

const listOf = (held: unknown): unknown[] => (Array.isArray(held) ? held : [])

export const waitsIn = (stop: { background_tasks?: unknown; session_crons?: unknown }): number =>
  listOf(stop.background_tasks).length + listOf(stop.session_crons).length

const record = (value: unknown): Record<string, unknown> => (typeof value === 'object' && value !== null ? (value as Record<string, unknown>) : {})

const listedFrom = (value: unknown): Listed[] =>
  listOf(value).map(item => ({ content: String(record(item)['content'] ?? ''), status: String(record(item)['status'] ?? '') }))

const text = (value: unknown): string => (typeof value === 'string' ? value : '')

function shortName(safe: string): string {
  let limit = NAME_LIMIT
  while (looksSecret(clip(safe, limit))) limit -= 1
  return clip(safe, limit)
}

function repeats(whole: string, command: string): boolean {
  const ran = command.toLowerCase()
  const isInCommand = ran.includes(whole.slice(0, SCANNED).toLowerCase().replace(OUTER_MARKS, ''))
  const isAroundCommand = !ONE_WORD.test(ran) && whole.toLowerCase().includes(ran)
  return ran !== '' && (isInCommand || isAroundCommand)
}

export function isSafeName(said: string, command: string): boolean {
  const ranPlain = plain(command.replace(STRING_START, ' '))
  const isFromCommand =
    repeats(unwrapped(said), ranPlain) ||
    repeats(plain(said), ranPlain) ||
    repeats(uncoloured(said), uncoloured(command.replace(TITLE_START, ' '))) ||
    repeats(visible(said), visible(command))
  return !isFromCommand && !readings(said).some(looksSecret)
}

function taskName(task: unknown): string {
  const { description, command, type } = record(task)
  const said = text(description)
  const kind = text(type)
  return (isSafeName(said, text(command)) ? shortName(unwrapped(said).slice(0, SCANNED)) : '') || (Object.hasOwn(TASK_WORDS, kind) ? TASK_WORDS[kind]! : OTHER_TASK)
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

export const isRefused = (answer: { deny?: string; isError?: boolean; result?: unknown }): boolean =>
  answer.deny !== undefined || answer.isError === true || record(answer.result)['success'] === false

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
