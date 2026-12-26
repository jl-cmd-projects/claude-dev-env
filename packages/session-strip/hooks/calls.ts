import type { ActionKind, ActionOutcome } from '../types'
import { placeFor } from './places.ts'
import { HIDDEN, LONGEST_READ, boundedHead, redact, redactUpTo } from './redact.ts'
import { isRefused, nameFrom } from './strip.ts'
import { clip } from './text.ts'

export type ToolCall = { tool?: unknown; tool_use_id?: unknown; agentId?: unknown } & Record<string, unknown>
export type ToolAnswer = { deny?: string; result?: unknown; text?: string; isError?: boolean; isReadOnly?: boolean }
export type PlanItem = { title: string; status: string }
export type Listed = PlanItem & { id: string }

export type PlanChange =
  | { kind: 'planned'; items: readonly PlanItem[]; isTodoList: boolean }
  | { kind: 'moved'; isAdvance: boolean; done: readonly number[]; start: number }
  | { kind: 'taskAdded'; id: string; title: string }
  | { kind: 'taskChanged'; id: string; title: string; status: string; isHelper: boolean }
  | { kind: 'tasksFound'; tasks: readonly Listed[] }

type Shape = { kind: ActionKind | 'by answer'; verb: string; target: string }

export const LABEL_LIMIT = 90
const TITLE_LIMIT = 100
export const SENTENCE_LIMIT = 130
export const LEARNED_LIMIT = 140
export const QUESTION_LIMIT = 500
export const REASON_LIMIT = 80

const SHAPE_BY_TOOL: Record<string, Shape> = {
  Read: { kind: 'look', verb: 'Read', target: 'file_path' },
  Grep: { kind: 'look', verb: 'Search the files', target: '' },
  Glob: { kind: 'look', verb: 'Find files', target: '' },
  WebFetch: { kind: 'look', verb: 'Open a web page', target: '' },
  WebSearch: { kind: 'look', verb: 'Search the web', target: '' },
  Skill: { kind: 'look', verb: 'Load the skill', target: 'skill' },
  Edit: { kind: 'change', verb: 'Edit', target: 'file_path' },
  Write: { kind: 'change', verb: 'Write', target: 'file_path' },
  NotebookEdit: { kind: 'change', verb: 'Edit', target: 'notebook_path' },
  Bash: { kind: 'by answer', verb: 'Run a command', target: '' },
  ExitPlanMode: { kind: 'look', verb: 'Approve the plan', target: '' },
  Agent: { kind: 'helper', verb: 'Helper:', target: 'description' },
  Task: { kind: 'helper', verb: 'Helper:', target: 'description' },
  Workflow: { kind: 'helper', verb: 'Helpers:', target: 'description' },
}
const UNDRAWN_TOOLS = new Set(['TaskCreate', 'TaskUpdate', 'TaskList', 'TaskGet', 'TodoWrite', 'ToolSearch', 'AskUserQuestion', 'ExitPlanMode'])
const RUNS_CHECKS = /\b(?:jest|lint|mypy|pytest|tests?|tsc|typecheck|vitest)\b(?![./])/i
const PLAN_TOOL = '__update_plan'
const HELPERS_SHARE = new Set(['TaskCreate', 'TaskUpdate'])
const PATH_FIELDS = new Set(['file_path', 'notebook_path'])
const FIELDS_LEFT_OUT = new Set(['tool', 'tool_use_id', 'agentId', 'description'])
const ATTEMPT_KEPT = 15_000
const SMALLEST_READ = 20
const INTERRUPTED = '[Request interrupted by user'
const HASH_SEED = 0x811c9dc5
const HASH_PRIME = 0x01000193

const text = (held: unknown): string => (typeof held === 'string' ? held : '')
const record = (held: unknown): Record<string, unknown> => (typeof held === 'object' && held !== null ? (held as Record<string, unknown>) : {})
const shown = (said: unknown, limit: number): string => clip(redact(text(said)), limit)

const plainName = (tool: string): string => redact(tool).replace(/^mcp__.*?__/, '').replace(/_+/g, ' ')
const shapeOf = (tool: string): Shape => SHAPE_BY_TOOL[tool] ?? { kind: 'by answer', verb: plainName(tool), target: '' }
const baseName = (path: string): string => path.split(/[\\/]/).filter(Boolean).at(-1) ?? path

export const isDrawn = (call: ToolCall): boolean => !UNDRAWN_TOOLS.has(text(call.tool)) && !text(call.tool).endsWith(PLAN_TOOL)

export const helperOf = (call: ToolCall): string => text(call.agentId)

export function kindAtStart(call: ToolCall): ActionKind {
  const { kind } = shapeOf(text(call.tool))
  return kind === 'by answer' ? 'run' : kind
}

export const kindAtEnd = (call: ToolCall, answer: ToolAnswer): ActionKind =>
  shapeOf(text(call.tool)).kind === 'by answer' && answer.isReadOnly ? 'look' : kindAtStart(call)

export function labelOf(call: ToolCall): string {
  const shape = shapeOf(text(call.tool))
  const description = text(call['description'])
  const name = nameFrom(description, text(call['command']))
  if (shape.kind === 'by answer' && name) return shown(name, LABEL_LIMIT)
  if (shape.target === '') return shown(RUNS_CHECKS.test(text(call['command'])) ? 'Run the checks' : shape.verb, LABEL_LIMIT)
  const target = shape.target === 'description' ? redact(name) || (description && HIDDEN) : redact(text(call[shape.target]))
  const named = PATH_FIELDS.has(shape.target) ? baseName(target) : (target.split('\n')[0] ?? '')
  return shown(`${shape.verb} ${named}`, LABEL_LIMIT)
}

export const placeOf = (call: ToolCall): string =>
  placeFor(text(call.tool), boundedHead(text(call['file_path']) || text(call['notebook_path']) || text(call['path'])), boundedHead(text(call['command'])))

export type Folders = { working: string; home: string }

function fullPath(said: string, { working, home }: Folders): string {
  const parts: string[] = []
  const path = home && /^~[\\/]/.test(said) ? `${home}${said.slice(1)}` : said
  const isFull = /^(?:~?[\\/]|[A-Za-z]:)/.test(path)
  for (const part of (isFull ? path : `${working}/${path}`).replace(/^([A-Za-z]):/, (_, drive: string) => drive.toLowerCase()).split(/[\\/]/)) {
    if (part === '..') parts.pop()
    else if (part && part !== '.') parts.push(part)
  }
  return parts.join('/')
}

export function targetOf(call: ToolCall, folders: Folders): string {
  const path = (text(call['file_path']) || text(call['notebook_path']) || text(call['path'])).trim()
  return path ? fullPath(path, folders) : text(call['url']) || text(call['command'])
}

function hashOf(words: string): string {
  let hash = HASH_SEED
  for (let index = 0; index < words.length; index += 1) hash = Math.imul(hash ^ words.charCodeAt(index), HASH_PRIME)
  return (hash >>> 0).toString(36)
}

function boundedReader(share: number): (said: string) => string {
  let kept = Math.floor(ATTEMPT_KEPT * share)
  let unread = Math.floor(LONGEST_READ * share)
  return said => {
    if (kept <= 0 || unread <= 0) return ''
    const read = redactUpTo(said, kept, unread)
    kept -= Math.max(read.length, SMALLEST_READ)
    unread -= Math.max(said.length, SMALLEST_READ)
    return read
  }
}

export function attemptOf(call: ToolCall): string {
  const fields = Object.entries(call).filter(([field]) => !FIELDS_LEFT_OUT.has(field))
  const share = 1 / fields.length
  const request = fields.map(([field, value]) => {
    const readWords = boundedReader(share)
    const safe = (_: string, held: unknown): unknown => {
      if (typeof held !== 'string') return held
      const read = readWords(held)
      return read.length > (ATTEMPT_KEPT * share) / 2 ? hashOf(read) : read
    }
    return boundedReader(share)(JSON.stringify({ [field]: value }, safe))
  })
  return hashOf([text(call.tool), ...request.sort()].join('\n'))
}

export function outcomeOf(answer: ToolAnswer): ActionOutcome {
  if (answer.isError && text(answer.text).trimEnd().split('\n').at(-1)?.startsWith(INTERRUPTED)) return 'stopped'
  return answer.deny !== undefined || answer.isError ? 'failed' : 'passed'
}

const RAN_AND_FAILED = /^\s*(?:Exit code|<tool_use_error>)/
const TERM_ESCAPE =
  /(?:\u001bP|\u0090)tmux;(?:[^\u001b\u0090\u009c]|\u001b\u001b)*(?:\u001b\\|\u009c|$)|(?:\u001b\[|\u009b)[0-?]*[ -/]*[@-~]|(?:\u001b\]|\u009d)[^\u0007\u001b\u009c]*(?:\u0007|\u001b\\|\u009c)|(?:\u001b\]|\u009d)[^\u0007\u001b\u009c\r\n]*|(?:\u001bP|\u0090)[^\u001b\u009c\r\n]*|\u001b(?:[$-/]+[0-~]?|\\)/g
const CONTROL_CHAR = /[\p{Cf}\u0000-\u0008\u000b-\u000c\u000e-\u001f\u007f-\u0084\u0086-\u009f]/gu

const firstLine = (raw: string): string => {
  const safe = redact(raw.replace(TERM_ESCAPE, '')).replace(CONTROL_CHAR, ' ')
  const line = safe
    .split(/\r?\n/)
    .map(each => each.trim())
    .find(Boolean)
  return line ? clip(redact(line), REASON_LIMIT) : ''
}

export function reasonOf(answer: ToolAnswer): string {
  if (outcomeOf(answer) !== 'failed') return ''
  const payload = record(answer.result)
  for (const candidate of [text(answer.deny), text(answer.text), text(payload['error']), text(payload['stderr'])]) {
    if (!candidate) continue
    const cleaned = firstLine(candidate)
    if (cleaned) return cleaned
  }
  return ''
}

export const isTurnedDown = (answer: ToolAnswer): boolean => answer.deny !== undefined || (answer.isError === true && !RAN_AND_FAILED.test(text(answer.text)))

export function helperStarted(answer: ToolAnswer): string {
  const launched = record(answer.result)
  return launched['status'] === 'async_launched' ? text(launched['agentId']) : ''
}

export function questionOf(call: ToolCall): string {
  if (helperOf(call) || call.tool !== 'AskUserQuestion') return ''
  const asked = Array.isArray(call['questions']) ? call['questions'][0] : undefined
  return shown(record(asked)['question'], QUESTION_LIMIT) || 'The agent asked you a question'
}

const planItems = (listed: readonly unknown[]): PlanItem[] =>
  listed.map(entry => ({ title: shown(record(entry)['content'], TITLE_LIMIT), status: text(record(entry)['status']) }))

const tasksIn = (listed: readonly unknown[]): Listed[] =>
  listed.map(record).map(task => ({ id: text(task['id']), title: shown(task['subject'], TITLE_LIMIT), status: text(task['status']) }))

export function planChange(call: ToolCall, answer: ToolAnswer): PlanChange | null {
  const tool = text(call.tool)
  if (isRefused(answer) || (call.agentId !== undefined && !HELPERS_SHARE.has(tool))) return null
  if (tool.endsWith(PLAN_TOOL)) {
    if (Array.isArray(call['items'])) return { kind: 'planned', items: planItems(call['items']), isTodoList: false }
    const done = Array.isArray(call['done']) ? call['done'].filter((position): position is number => typeof position === 'number') : []
    return { kind: 'moved', isAdvance: call['advance'] === true, done, start: typeof call['start'] === 'number' ? call['start'] : 0 }
  }
  if (tool === 'TodoWrite' && Array.isArray(call['todos'])) return { kind: 'planned', items: planItems(call['todos']), isTodoList: true }
  if (tool === 'TaskUpdate') {
    return { kind: 'taskChanged', id: text(call['taskId']), title: shown(call['subject'], TITLE_LIMIT), status: text(call['status']), isHelper: call.agentId !== undefined }
  }
  if (tool === 'TaskList') {
    const { tasks } = record(answer.result)
    return Array.isArray(tasks) ? { kind: 'tasksFound', tasks: tasksIn(tasks) } : null
  }
  if (tool === 'TaskCreate') {
    const task = record(record(answer.result)['task'])
    return text(task['id']) ? { kind: 'taskAdded', id: text(task['id']), title: shown(task['subject'], TITLE_LIMIT) } : null
  }
  return null
}
