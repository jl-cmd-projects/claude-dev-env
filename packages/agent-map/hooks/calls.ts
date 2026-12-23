import type { AgentMapKind, AgentMapOutcome } from '../types'
import { HIDDEN_REPORT, readsSecrets } from './redact'
import { doing } from './plain'
import { placeFor } from './places'
import { failureReason, safeLine, safeLines } from './text'

export type ToolCall = { tool?: unknown; tool_use_id?: unknown; agentId?: unknown } & Record<string, unknown>
export type ToolAnswer = { deny?: string; result?: unknown; text?: string; isError?: boolean; isReadOnly?: boolean }
export type PlanItem = { title: string; status: string }

export type PlanChange =
  | { kind: 'planned'; items: readonly PlanItem[] }
  | { kind: 'moved'; isAdvance: boolean; done: readonly number[]; start: number }
  | { kind: 'taskAdded'; id: string; title: string }
  | { kind: 'taskChanged'; id: string; title: string; status: string }

type Shape = { kind: AgentMapKind | 'by answer'; verb: string; target: string }

export const LABEL_LIMIT = 90
const TITLE_LIMIT = 60
export const SENTENCE_LIMIT = 130
const DETAIL_LINE_LIMIT = 220
const DETAIL_LINES = 3
const REPORT_LINE_LIMIT = 160
const REPORT_LINES = 6
const QUESTION_LIMIT = 200

const SHAPE_BY_TOOL: Record<string, Shape> = {
  Read: { kind: 'look', verb: 'Read', target: 'file_path' },
  Grep: { kind: 'look', verb: 'Search for', target: 'pattern' },
  Glob: { kind: 'look', verb: 'Find files', target: 'pattern' },
  WebFetch: { kind: 'look', verb: 'Open', target: 'url' },
  WebSearch: { kind: 'look', verb: 'Search the web for', target: 'query' },
  Skill: { kind: 'look', verb: 'Load the skill', target: 'skill' },
  Edit: { kind: 'change', verb: 'Edit', target: 'file_path' },
  Write: { kind: 'change', verb: 'Write', target: 'file_path' },
  NotebookEdit: { kind: 'change', verb: 'Edit', target: 'notebook_path' },
  Bash: { kind: 'by answer', verb: '', target: 'command' },
  Agent: { kind: 'helper', verb: 'Helper:', target: 'description' },
  Task: { kind: 'helper', verb: 'Helper:', target: 'description' },
  Workflow: { kind: 'helper', verb: 'Helpers:', target: 'description' },
}
const UNDRAWN_TOOLS = new Set(['TaskCreate', 'TaskUpdate', 'TaskList', 'TaskGet', 'TodoWrite', 'ToolSearch', 'AskUserQuestion'])
const PLAN_TOOL = '__update_plan'
const PATH_FIELDS = new Set(['file_path', 'notebook_path'])
const FIELDS_LEFT_OUT = new Set(['tool', 'tool_use_id', 'agentId', 'content', 'old_string', 'new_string', 'new_source', 'prompt'])
const FIELDS_NOT_NAMING_A_RESOURCE = new Set(['tool', 'tool_use_id', 'agentId', 'description', 'content', 'old_string', 'new_string', 'new_source', 'prompt'])
const SEARCH_COMMAND = /\b(?:grep|rg|ag)\b/
const PRINTABLE = new Set(['string', 'number', 'boolean'])

const text = (held: unknown): string => (typeof held === 'string' ? held : '')
const record = (held: unknown): Record<string, unknown> => (typeof held === 'object' && held !== null ? (held as Record<string, unknown>) : {})

const plainName = (tool: string): string => tool.replace(/^mcp__.*?__/, '').replace(/_+/g, ' ')
const shapeOf = (tool: string): Shape => SHAPE_BY_TOOL[tool] ?? { kind: 'by answer', verb: plainName(tool), target: '' }
const baseName = (path: string): string => path.split(/[\\/]/).filter(Boolean).at(-1) ?? path

export const isDrawn = (call: ToolCall): boolean => !UNDRAWN_TOOLS.has(text(call.tool)) && !text(call.tool).endsWith(PLAN_TOOL)

export const helperOf = (call: ToolCall): string => text(call.agentId)

export function kindAtStart(call: ToolCall): AgentMapKind {
  const { kind } = shapeOf(text(call.tool))
  return kind === 'by answer' ? 'run' : kind
}

export const kindAtEnd = (call: ToolCall, answer: ToolAnswer): AgentMapKind =>
  shapeOf(text(call.tool)).kind === 'by answer' && answer.isReadOnly ? 'look' : kindAtStart(call)

export function labelOf(call: ToolCall): string {
  const shape = shapeOf(text(call.tool))
  const target = text(call[shape.target])
  if (shape.kind === 'by answer' && text(call['description'])) return safeLine(call['description'], LABEL_LIMIT)
  const named = PATH_FIELDS.has(shape.target) ? baseName(target) : (target.split('\n')[0] ?? '')
  return safeLine(`${shape.verb} ${named}`, LABEL_LIMIT)
}

export function doingOf(call: ToolCall): string {
  const label = labelOf(call)
  if (shapeOf(text(call.tool)).kind === 'helper') return `Handing “${safeLine(call['description'], LABEL_LIMIT) || 'a task'}” to a helper`
  const activity = doing(label)
  if (activity) return activity
  return call.tool === 'Bash' && text(call['description']) === '' ? `Running ${label}` : `Working on “${label}”`
}

export const placeOf = (call: ToolCall): string =>
  placeFor(text(call.tool), text(call['file_path']) || text(call['notebook_path']) || text(call['path']), text(call['command']))

function requestOf(call: ToolCall): string {
  const { target } = shapeOf(text(call.tool))
  if (target) return text(call[target])
  return Object.entries(call)
    .filter(([field, held]) => !FIELDS_LEFT_OUT.has(field) && PRINTABLE.has(typeof held))
    .map(([field, held]) => `${field}: ${String(held)}`)
    .join('\n')
}

export const detailOf = (call: ToolCall): string => `${call.tool === 'Bash' ? '$ ' : ''}${safeLines(requestOf(call), DETAIL_LINES, DETAIL_LINE_LIMIT)}`
export const outcomeOf = (answer: ToolAnswer): AgentMapOutcome => (answer.deny !== undefined || answer.isError ? 'failed' : 'passed')
export const reportLines = (said: string): string => safeLines(said, REPORT_LINES, REPORT_LINE_LIMIT)

const stringsIn = (held: unknown): string[] => {
  if (typeof held === 'string') return [held]
  return Object.values(record(held)).flatMap(stringsIn)
}

const opensSecrets = (call: ToolCall): boolean =>
  Object.entries(call).some(([field, held]) => !FIELDS_NOT_NAMING_A_RESOURCE.has(field) && stringsIn(held).some(readsSecrets))

const fileOfMatch = (line: string): string => line.split(/:|-\d+-/)[0] ?? ''

const isSearch = (call: ToolCall): boolean => call.tool === 'Grep' || (call.tool === 'Bash' && SEARCH_COMMAND.test(text(call['command'])))

function saidBy(call: ToolCall, answer: ToolAnswer): string {
  const said = answer.deny ?? answer.text ?? ''
  return isSearch(call) ? said.split('\n').filter(line => !readsSecrets(fileOfMatch(line))).join('\n') : said
}

export const reasonOf = (call: ToolCall, answer: ToolAnswer): string =>
  outcomeOf(answer) === 'failed' && !opensSecrets(call) ? failureReason(saidBy(call, answer), REPORT_LINE_LIMIT) : ''

export function reportOf(call: ToolCall, answer: ToolAnswer): string {
  if (opensSecrets(call)) return HIDDEN_REPORT
  const lines = reportLines(saidBy(call, answer))
  const reason = reasonOf(call, answer)
  return reason && !lines.includes(reason) ? `${lines}\n${reason}` : lines
}

export function helperStarted(answer: ToolAnswer): string {
  const launched = record(answer.result)
  return launched['status'] === 'async_launched' ? text(launched['agentId']) : ''
}

export function questionOf(call: ToolCall): string {
  if (helperOf(call) || call.tool !== 'AskUserQuestion') return ''
  const asked = Array.isArray(call['questions']) ? call['questions'][0] : undefined
  return safeLine(record(asked)['question'], QUESTION_LIMIT) || 'The agent asked you a question'
}

const planItems = (listed: readonly unknown[]): PlanItem[] =>
  listed.map(entry => ({ title: safeLine(record(entry)['content'], TITLE_LIMIT), status: text(record(entry)['status']) }))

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
    return { kind: 'taskChanged', id: text(call['taskId']), title: safeLine(call['subject'], TITLE_LIMIT), status: text(call['status']) }
  if (tool === 'TaskCreate') {
    const task = record(record(answer.result)['task'])
    return text(task['id']) ? { kind: 'taskAdded', id: text(task['id']), title: safeLine(task['subject'], TITLE_LIMIT) } : null
  }
  return null
}
