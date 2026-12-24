import type { ActionKind, ActionOutcome } from '../types'
import { placeFor } from './places.ts'
import { boundedHead, redact, redactHead } from './redact.ts'
import { safeDescription } from './strip.ts'
import { clip } from './text.ts'

export type ToolCall = { tool?: unknown; tool_use_id?: unknown; agentId?: unknown } & Record<string, unknown>
export type ToolAnswer = { deny?: string; result?: unknown; text?: string; isError?: boolean; isReadOnly?: boolean }
export type PlanItem = { title: string; status: string }

export type PlanChange =
  | { kind: 'planned'; items: readonly PlanItem[] }
  | { kind: 'moved'; isAdvance: boolean; done: readonly number[]; start: number }
  | { kind: 'taskAdded'; id: string; title: string }
  | { kind: 'taskChanged'; id: string; title: string; status: string }

type Shape = { kind: ActionKind | 'by answer'; verb: string; target: string }

export const LABEL_LIMIT = 90
const TITLE_LIMIT = 60
const UNNAMED_HELPER = 'Helper at work'
export const SENTENCE_LIMIT = 130
const QUESTION_LIMIT = 200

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
  Agent: { kind: 'helper', verb: 'Helper:', target: 'description' },
  Task: { kind: 'helper', verb: 'Helper:', target: 'description' },
  Workflow: { kind: 'helper', verb: 'Helpers:', target: 'description' },
}
const UNDRAWN_TOOLS = new Set(['TaskCreate', 'TaskUpdate', 'TaskList', 'TaskGet', 'TodoWrite', 'ToolSearch', 'AskUserQuestion'])
const PLAN_TOOL = '__update_plan'
const PATH_FIELDS = new Set(['file_path', 'notebook_path'])
const FIELDS_LEFT_OUT = new Set(['tool', 'tool_use_id', 'agentId', 'description'])
const ATTEMPT_READ = 16_000
const SMALLEST_READ = 20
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
  const isDescribed = shape.target === 'description'
  const description = isDescribed || shape.kind === 'by answer' ? safeDescription(call['description'], call['command']) : ''
  if (shape.kind === 'by answer' && description) return shown(description, LABEL_LIMIT)
  if (isDescribed && !description) return UNNAMED_HELPER
  const target = redact(isDescribed ? description : text(call[shape.target]))
  if (shape.target === '') return shown(shape.verb, LABEL_LIMIT)
  const named = PATH_FIELDS.has(shape.target) ? baseName(target) : (target.split('\n')[0] ?? '')
  return shown(`${shape.verb} ${named}`, LABEL_LIMIT)
}

export const placeOf = (call: ToolCall): string =>
  placeFor(text(call.tool), boundedHead(text(call['file_path']) || text(call['notebook_path']) || text(call['path'])), boundedHead(text(call['command'])))

function hashOf(words: string): string {
  let hash = HASH_SEED
  for (let index = 0; index < words.length; index += 1) hash = Math.imul(hash ^ words.charCodeAt(index), HASH_PRIME)
  return (hash >>> 0).toString(36)
}

function boundedReader(): (said: string) => string {
  let left = ATTEMPT_READ
  return said => {
    if (left === 0) return `${said.length}`
    const read = said.length > left ? `${redactHead(said, left)} ${said.length}` : redactHead(said, left)
    left = Math.max(0, left - Math.max(said.length, SMALLEST_READ))
    return read
  }
}

export function attemptOf(call: ToolCall): string {
  const readWords = boundedReader()
  const readField = boundedReader()
  const safe = (_: string, held: unknown): unknown => {
    if (typeof held !== 'string') return held
    const read = readWords(held)
    return boundedHead(held) === held ? read : hashOf(read)
  }
  const request = Object.entries(call)
    .filter(([field]) => !FIELDS_LEFT_OUT.has(field))
    .map(([field, value]) => ({ field, value, size: String(JSON.stringify(value)).length }))
    .sort((one, other) => one.size - other.size || (one.field < other.field ? -1 : 1))
    .map(({ field, value }) => readField(JSON.stringify({ [field]: value }, safe)))
  return hashOf(request.sort().join('\n'))
}

export const outcomeOf = (answer: ToolAnswer): ActionOutcome => (answer.deny !== undefined || answer.isError ? 'failed' : 'passed')

export function helperStarted(answer: ToolAnswer): string {
  const launched = record(answer.result)
  return launched['status'] === 'async_launched' ? text(launched['agentId']) : ''
}

export const backgroundOf = (answer: ToolAnswer): string => text(record(answer.result)['backgroundTaskId'])

export function questionOf(call: ToolCall): string {
  if (helperOf(call) || call.tool !== 'AskUserQuestion') return ''
  const asked = Array.isArray(call['questions']) ? call['questions'][0] : undefined
  return shown(record(asked)['question'], QUESTION_LIMIT) || 'The agent asked you a question'
}

const planItems = (listed: readonly unknown[]): PlanItem[] =>
  listed.map(entry => ({ title: shown(record(entry)['content'], TITLE_LIMIT), status: text(record(entry)['status']) }))

export function planChange(call: ToolCall, answer: ToolAnswer): PlanChange | null {
  if (helperOf(call) || outcomeOf(answer) === 'failed') return null
  const tool = text(call.tool)
  if (tool.endsWith(PLAN_TOOL)) {
    if (Array.isArray(call['items'])) return { kind: 'planned', items: planItems(call['items']) }
    const done = Array.isArray(call['done']) ? call['done'].filter((position): position is number => typeof position === 'number') : []
    return { kind: 'moved', isAdvance: call['advance'] === true, done, start: typeof call['start'] === 'number' ? call['start'] : 0 }
  }
  if (tool === 'TodoWrite' && Array.isArray(call['todos'])) return { kind: 'planned', items: planItems(call['todos']) }
  if (tool === 'TaskUpdate')
    return { kind: 'taskChanged', id: text(call['taskId']), title: shown(call['subject'], TITLE_LIMIT), status: text(call['status']) }
  if (tool === 'TaskCreate') {
    const task = record(record(answer.result)['task'])
    return text(task['id']) ? { kind: 'taskAdded', id: text(task['id']), title: shown(task['subject'], TITLE_LIMIT) } : null
  }
  return null
}
