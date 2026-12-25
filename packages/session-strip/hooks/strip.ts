import type { State, Status, Step } from '../types'
import type { Listed } from './calls.ts'
import { HIDDEN, closingPart, mayHoldASecret, redact } from './redact.ts'
import { isFromApp } from './steps.ts'
import { ASKS, clip, clipQuestion, withoutOffers } from './text.ts'

type Tone = 'headline' | 'doing' | 'ask' | 'current' | 'step' | 'archive' | 'told'
type Words = { text: string; tone: Tone }
export type Line = Words & { rows: number }
export type Extras = { columns: number; isArchivable: boolean; told: string; doing?: string; wholeAsk?: string }

export type Event =
  | { kind: 'listed'; items: readonly Listed[] }
  | { kind: 'asked'; question: string }
  | { kind: 'answered' }
  | { kind: 'replied' }
  | { kind: 'started' }
  | { kind: 'finished'; answer: string; reason: string }
  | { kind: 'waiting'; count: number; on?: string }
  | { kind: 'heldUp'; waitingFor: string }
  | { kind: 'failing'; stuckOn: string }
  | { kind: 'judged'; outcome: Verdict }

export type Verdict = 'left' | 'unknown' | 'done' | 'none'
export type ToolCall = { tool?: unknown; agentId?: unknown } & Record<string, unknown>

export type OldState = { steps: readonly Step[]; ask: string; isStopped: boolean }

export const EMPTY: State = { steps: [], ask: '', waits: 0, outcome: 'none' }
export const HEADLINES = {
  needs: '✋ I need you',
  stuck: '⚠️ Stuck on: something that keeps failing',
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
const FAILING_LIMIT = 80
const SCHEDULED = 'a scheduled check'
const SCANNED = 400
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
const TASK_WORDS: Record<string, string> = { shell: 'a command', subagent: 'a helper', monitor: 'a watcher', workflow: 'a workflow', teammate: 'a teammate', session: 'another session' }
const OTHER_TASK = 'a background task'
const MARKS: Record<Status, string> = { completed: '✓', in_progress: '▶', pending: '○' }
const URGENCY: Record<Status, number> = { completed: 0, pending: 1, in_progress: 2 }

export const clean = (value: unknown): string => (typeof value === 'string' ? clip(redact(value), TEXT_LIMIT) : '')

const asking = (value: unknown): string => (typeof value === 'string' ? clipQuestion(redact(value), TEXT_LIMIT) : '')

const isStatus = (value: unknown): value is Status => value === 'pending' || value === 'in_progress' || value === 'completed'

function onlyCurrent(steps: readonly Step[]): Step[] {
  const kept = steps.find(step => step.status === 'in_progress')?.id
  return steps.map(step => (step.status === 'in_progress' && step.id !== kept ? { ...step, status: 'pending' } : step))
}

function listed(items: readonly Listed[]): Step[] {
  const steps = items.map((item): Step => {
    const content = item.status === 'deleted' ? '' : clean(item.title)
    return { id: item.id, content, status: content && isStatus(item.status) ? item.status : 'pending' }
  })
  return onlyCurrent(steps)
}

const unfinished = (steps: readonly Step[]): Step[] => steps.filter(step => step.content && step.status !== 'completed')

function isOnLastPlanStep(steps: readonly Step[]): boolean {
  const rest = unfinished(steps)
  return rest.length === 1 && rest[0]!.status === 'in_progress' && isFromApp(rest[0]!)
}

const checkedOff = (steps: readonly Step[]): readonly Step[] =>
  isOnLastPlanStep(steps) ? steps.map(step => (step.status === 'in_progress' ? { ...step, status: 'completed' } : step)) : steps

export const isAllDone = (state: State): boolean => state.outcome === 'done' && unfinished(state.steps).length === 0

const CLOSING_LINES = 5
const FENCED = /```[\s\S]*?```/g
const LIST_LINE = /^\s*(?:\||\*\*\S|(?:[-+*•]|\(?(?:\d+|[A-Za-z])[.)])\s)|^\s{2,}\S|:[*\s]*$/
const HEADING = /^\s*(?:#|[-+*•]\s|\*\*(?:what|when|where|why|do you need)\b.*\*\*\s*$)/i
const LEADS_TO_CHOICES = /^[^\p{L}\p{N}\p{So}]*(?:(?:(?:(?:here|these|there|the|your|my|i see|we have)\s+(?:\w+\s+){0,3})?(?:options|choices)(?:\s+(?:are|i see|i found|we have|you have))?|(?:please\s+)?(?:pick|choose|you can (?:pick|choose))(?:\s+\w+){0,4})\s*:\W*)?$/iu
const LEAVES_THE_CHOICE =
  /^\W*(?:please )?(?:pick|choose) one\b|\b(?:let me know|tell me|your (?:pick|choice|call)|(?:reply|answer|respond) with|my recommendation|i(?:['\u2019]d| would)? (?:recommend|suggest|lean)|i(?:['\u2019]d| would) (?:pick|choose|go with))\b/i
const ASKS_FOR_A_CHOICE =
  /\b(?:(?:should|shall|may) (?:i|we)|would you (?:like|prefer|rather)|do you (?:want|prefer|need(?! to\b))|want me|for you\?|(?:could|can) you (?:pick|choose|tell|confirm|decide))\b|^which\b.*\bdo you\b|^which(?: of (?:these|those|them)| \w+)?\?/i

const writtenLines = (said: string): string[] => said.split('\n').map(line => line.replace(/[*`]|^\s*#+\s/g, '').trim()).filter(Boolean)

const endsAsking = (line: string): boolean => LEADS_TO_CHOICES.test(writtenLines(line)[0]!.split(/[?？]/).pop()!)
const asksIn = (line: string): boolean => ASKS.test(withoutOffers(writtenLines(line)[0]!))
const headsAList = (line: string, next = ''): boolean => !HEADING.test(line) && endsAsking(line) && ASKS_FOR_A_CHOICE.test(writtenLines(line)[0]!) && LIST_LINE.test(next) && asksIn(line)

export function questionIn(answer: string): string {
  const lines = answer.replace(FENCED, '').split('\n').filter(line => writtenLines(line).length > 0)
  const isHead = (line: string, index: number): boolean => headsAList(line, lines[index + 1])
  const above = lines.slice(0, -CLOSING_LINES).findLastIndex((line, index) => !LIST_LINE.test(line) || isHead(line, index))
  const isLeftOpen = above >= 0 && isHead(lines[above]!, above) && lines.slice(above + 1).every(line => LIST_LINE.test(line) || LEAVES_THE_CHOICE.test(line))
  const found = lines.slice(-CLOSING_LINES).findLast(asksIn) ?? (isLeftOpen ? lines[above] : '')
  if (!found) return ''
  const asked = writtenLines(found)[0]!
  const isShownAsWritten = writtenLines(closingPart(answer)).includes(redact(asked))
  return isShownAsWritten ? asking(withoutOffers(redact(asked))) : HIDDEN
}

export function reduce(state: State, event: Event): State {
  switch (event.kind) {
    case 'listed':
      return { ...state, steps: listed(event.items) }
    case 'asked':
      return { ...state, ask: asking(event.question) || state.ask }
    case 'answered':
    case 'replied':
      return { ...state, ask: '' }
    case 'started':
      return { ...state, waits: 0, waitingOn: '', stuckOn: '', outcome: 'none' }
    case 'finished':
      return { ...state, ask: questionIn(event.answer) || state.ask, outcome: event.reason === 'answer' ? 'checking' : 'stopped' }
    case 'waiting':
      return { ...state, waits: event.count, waitingOn: event.on ?? '', outcome: state.outcome }
    case 'heldUp':
      return { ...state, waitingFor: clean(event.waitingFor) }
    case 'failing':
      return { ...state, stuckOn: clean(event.stuckOn) }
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

const stepLine = (step: Step): Words => ({ text: `${MARKS[step.status]} ${step.content}`, tone: step.status === 'in_progress' ? 'current' : 'step' })

function fitted(steps: readonly Step[], room: number): Words[] {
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

const askedOf = (state: State): string => state.ask || (state.waitingFor ?? '')

export function standing(state: State, isWorking: boolean): keyof typeof HEADLINES {
  if (askedOf(state)) return 'needs'
  if (isWorking) return state.stuckOn ? 'stuck' : 'working'
  if (state.outcome === 'stopped') return 'stopped'
  if (state.waits > 0) return 'waiting'
  const isUndecided = state.outcome === 'checking' || state.outcome === 'unknown'
  if (unfinished(state.steps).length > 0 && !(isUndecided && isOnLastPlanStep(state.steps))) return 'left'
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

export const safeName = (saved: string): string => (readings(saved).flatMap(reading => reading.split(NAME_BREAK)).some(mayHoldASecret) ? '' : unwrapped(saved))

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
  waitingFor: cleanSaved(state.waitingFor ?? ''),
  stuckOn: cleanSaved(state.stuckOn ?? ''),
})

function headline(state: State, isWorking: boolean): string {
  const now = standing(state, isWorking)
  if (now === 'stuck') return `⚠️ Stuck on: ${clip(state.stuckOn ?? '', FAILING_LIMIT)}`
  return now === 'waiting' && state.waitingOn ? `⏳ Waiting on: ${state.waitingOn}` : HEADLINES[now]
}

const MOST_TOLD_ROWS = 3
const FIRST_TO_WIDEN: readonly Tone[] = ['ask', 'told', 'headline', 'current', 'step', 'archive', 'doing']
const WIDE = /[\u2e80-\ud7ff\uf900-\uffef\u{20000}-\u{3fffd}]|\p{Extended_Pictographic}|\p{Regional_Indicator}{2}/u
const ZERO = /^[\p{Mn}\ufe0f\u200d]+$/u
const ASCII = /^[\x00-\x7f]*$/
const GRAPHEMES = new Intl.Segmenter(undefined, { granularity: 'grapheme' })

const graphemeWidth = (cluster: string): number => (cluster.length === 1 && cluster.charCodeAt(0) < 0x300 ? 1 : WIDE.test(cluster) ? 2 : ZERO.test(cluster) ? 0 : 1)

function wrappedRows(line: string, columns: number): number {
  if (!Number.isFinite(columns)) return 1
  const width = Math.max(1, Math.floor(columns))
  if (line.length <= width && !WIDE.test(line)) return 1
  let rows = 1
  let col = 0
  let space = 0
  for (const token of line.match(/\S+|\s+/g) ?? []) {
    if (/^\s/.test(token)) {
      space += token.length
      continue
    }
    const isAscii = ASCII.test(token)
    const clusters = isAscii ? null : Array.from(GRAPHEMES.segment(token), ({ segment }) => segment)
    const wordWidth = clusters ? clusters.reduce((sum, cluster) => sum + graphemeWidth(cluster), 0) : token.length
    if (col === 0 && space > 0) {
      rows += Math.floor(space / width)
      col = space % width
    }
    if (col > 0 && col + space + wordWidth <= width) {
      col += space + wordWidth
    } else {
      if (col > 0) {
        rows += 1
        col = 0
      }
      if (clusters) {
        for (const cluster of clusters) {
          const w = graphemeWidth(cluster)
          if (col > 0 && col + w > width) {
            rows += 1
            col = w
          } else col += w
        }
      } else {
        const extra = Math.floor((token.length - 1) / width)
        rows += extra
        col = token.length - extra * width
      }
    }
    space = 0
  }
  return rows
}

export function rowsWanted({ text, tone }: Words, columns: number): number {
  if (tone === 'doing') return 1
  const cap = tone === 'told' ? MOST_TOLD_ROWS : Infinity
  let rows = 0
  for (const line of text.split('\n')) {
    rows += wrappedRows(line, columns)
    if (rows >= cap) return cap
  }
  return rows
}

function widened(lines: readonly Words[], maxRows: number, columns: number): Line[] {
  let spare = maxRows - lines.length
  const rows = new Map<Words, number>()
  for (const line of lines.toSorted((one, other) => FIRST_TO_WIDEN.indexOf(one.tone) - FIRST_TO_WIDEN.indexOf(other.tone))) {
    const more = Math.min(rowsWanted(line, columns) - 1, spare)
    rows.set(line, 1 + more)
    spare -= more
  }
  const share = Math.floor(spare / lines.length)
  return lines.map(line => ({ ...line, rows: rows.get(line)! + (line.tone === 'told' || line.tone === 'doing' ? 0 : share) }))
}

export function view(saved: State, isWorking: boolean, maxRows: number, { columns, isArchivable, told, doing = '', wholeAsk = '' }: Extras = { columns: Infinity, isArchivable: false, told: '' }): Line[] {
  const state = hiddenAgain(saved)
  const steps = shownSteps(state.steps)
  const asked = wholeAsk ? redact(wholeAsk) : askedOf(state)
  const top: Words[] = maxRows === 1 && asked ? [{ text: `→ ${asked}`, tone: 'ask' }] : [{ text: headline(state, isWorking), tone: 'headline' }]
  if (asked && maxRows !== 1) top.push({ text: `→ ${asked}`, tone: 'ask' })
  const bottom: Words[] = []
  if (isArchivable) bottom.push({ text: 'Archive', tone: 'archive' })
  if (told) bottom.push({ text: told, tone: 'told' })
  while (bottom.length > Math.max(0, maxRows - top.length)) bottom.shift()

  let room = maxRows - top.length - bottom.length
  if (doing && !asked && room > Math.min(1, steps.length)) {
    top.push({ text: doing, tone: 'doing' })
    room -= 1
  }
  const extraOf = (lines: readonly Words[], wanted: Tone): number => lines.filter(({ tone }) => tone === wanted).reduce((sum, line) => sum + rowsWanted(line, columns) - 1, 0)
  const keptForAsk = Math.min(extraOf(top, 'ask'), Math.max(0, room))
  const kept = keptForAsk + Math.min(extraOf(bottom, 'told'), Math.max(0, room - keptForAsk - 1))
  return widened([...top, ...fitted(steps, room - kept), ...bottom].slice(0, Math.max(0, maxRows)), maxRows, columns)
}

const listOf = (held: unknown): unknown[] => (Array.isArray(held) ? held : [])

export type Work = { background_tasks?: unknown; session_crons?: unknown }

export const waitsIn = (stop: Work): number =>
  listOf(stop.background_tasks).length + listOf(stop.session_crons).length

const record = (value: unknown): Record<string, unknown> => (typeof value === 'object' && value !== null ? (value as Record<string, unknown>) : {})

const text = (value: unknown): string => (typeof value === 'string' ? value : '')

function shortName(safe: string): string {
  let limit = NAME_LIMIT
  while (mayHoldASecret(clip(safe, limit))) limit -= 1
  return clip(safe, limit)
}

function repeats(whole: string, command: string): boolean {
  const ran = command.toLowerCase()
  const isInCommand = ran.includes(whole.slice(0, SCANNED).toLowerCase().replace(OUTER_MARKS, ''))
  const isAroundCommand = !ONE_WORD.test(ran) && whole.toLowerCase().includes(ran)
  return ran !== '' && (isInCommand || isAroundCommand)
}

export function nameFrom(said: string, command: string): string {
  const ranPlain = plain(command.replace(STRING_START, ' '))
  const isFromCommand =
    repeats(unwrapped(said), ranPlain) ||
    repeats(plain(said), ranPlain) ||
    repeats(uncoloured(said), uncoloured(command.replace(TITLE_START, ' '))) ||
    repeats(visible(said), visible(command))
  return isFromCommand || readings(said).some(mayHoldASecret) ? '' : unwrapped(said)
}

function taskName(task: unknown): string {
  const { description, command, type } = record(task)
  const kind = text(type)
  return shortName(nameFrom(text(description), text(command)).slice(0, SCANNED)) || (Object.hasOwn(TASK_WORDS, kind) ? TASK_WORDS[kind]! : OTHER_TASK)
}

export function waitingOn(stop: Work): string {
  const all = [...listOf(stop.background_tasks).map(taskName), ...listOf(stop.session_crons).map(() => SCHEDULED)]
  const shown = [...new Set(all)].slice(0, NAMES_SHOWN)
  const more = all.length > shown.length ? ` +${all.length - shown.length} more` : ''
  return `${shown.join(' · ')}${more}`
}

const STOPPED_TASK = /<task-id>([^<]+)<\/task-id>[^]*?<status>killed<\/status>/

export function withoutStopped(work: Work, notice: { origin?: unknown; message?: unknown }): Work {
  if (record(notice.origin)['kind'] !== 'engine') return work
  const said = listOf(record(notice.message)['content']).map(block => text(record(block)['text'])).join('\n')
  const stopped = STOPPED_TASK.exec(said)?.[1]
  if (stopped === undefined) return work
  const tasks = listOf(work.background_tasks)
  const left = tasks.filter(task => record(task)['id'] !== stopped)
  return left.length < tasks.length ? { ...work, background_tasks: left } : work
}

export function questionAsked(call: ToolCall): string {
  if (call.agentId !== undefined || call.tool !== 'AskUserQuestion') return ''
  const questions = call['questions']
  return asking(record(Array.isArray(questions) ? questions[0] : undefined)['question'])
}

export const isRefused = (answer: { deny?: string; isError?: boolean; result?: unknown }): boolean =>
  answer.deny !== undefined || answer.isError === true || record(answer.result)['success'] === false

const AUTOMATED_ORIGINS = ['task-notification', 'scheduled-trigger', 'peer', 'peer-send-message', 'plugin']

const LEAD_IN = /^(?:(?:and|but|so|also|wait|hold on|hmm+|hey|hi|first)\b[\s,.:!-]*)+/i
const SUBJECT = '(?:it|that|this|the|you|i|we|they|there|these|those|your|my|our)'
const HELPER = '(?:is|are|was|were|do|does|did|can|could|should|would|will|has|have)'
const ASKING_FORMS = [
  `(?:what|when|where|who|how|why) ${HELPER} ${SUBJECT}`,
  `(?:what|which|how) (?!${SUBJECT} )\\w+ (?:\\w+ )?${HELPER} ${SUBJECT}`,
  "(?:what|when|where|who|how|why)['\\u2019]?s (?:the|that|this|it|up|your|my|wrong|left|going|happening)",
  'what (?:happened|happens|changed)',
  `(?:what|which|where|who) ${HELPER}`,
  'how (?:long|many|much|big|old|far|often)',
  `(?:is|are|was|were|does|has) ${SUBJECT}`,
  '(?:did|do|have) (?:i|you|we|they)',
  '(?:did|will) (?:it|they|the)',
]
const ASKING = new RegExp(
  `^(?:(?:${ASKING_FORMS.join('|')})(?!\\w).*[?？]$|(?:what|which) (?:time|day|date|month|year) (?:is|was) (?:it|that|this)(?!\\w))`,
  'i',
)
const GOES_ON = /[,;，]|\b(?:and|then|so|waiting)\b/i

export function asksBack(reply: string): boolean {
  const said = reply.split(/(?<=[.!?。！？])\s+|\n+/).map(sentence => sentence.trim().replace(LEAD_IN, '')).filter(Boolean)
  return said.length > 0 && said.every(sentence => ASKING.test(sentence) && !GOES_ON.test(sentence))
}

export const isFromPerson = (originKind: unknown): boolean => !AUTOMATED_ORIGINS.includes(text(originKind))
