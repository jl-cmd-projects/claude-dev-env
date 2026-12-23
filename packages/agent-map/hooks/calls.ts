import type { AgentMapKind, AgentMapOutcome } from '../types'
import { safeLine } from './text'

export type ToolCall = { tool?: unknown; tool_use_id?: unknown; agentId?: unknown } & Record<string, unknown>
export type ToolAnswer = { deny?: string; result?: unknown; text?: string; isError?: boolean; isReadOnly?: boolean }
export type PlanItem = { title: string; status: string }

type Shape = { kind: AgentMapKind | 'by answer'; verb: string; target: string }

const LABEL_LIMIT = 90
const TITLE_LIMIT = 60
export const SENTENCE_LIMIT = 130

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
const PATH_FIELDS = new Set(['file_path', 'notebook_path'])

const text = (held: unknown): string => (typeof held === 'string' ? held : '')
const record = (held: unknown): Record<string, unknown> => (typeof held === 'object' && held !== null ? (held as Record<string, unknown>) : {})

const plainName = (tool: string): string => tool.replace(/^mcp__.*?__/, '').replace(/_+/g, ' ')
const shapeOf = (tool: string): Shape => SHAPE_BY_TOOL[tool] ?? { kind: 'by answer', verb: plainName(tool), target: '' }
const baseName = (path: string): string => path.split(/[\\/]/).filter(Boolean).at(-1) ?? path

export const isDrawn = (call: ToolCall): boolean => !UNDRAWN_TOOLS.has(text(call.tool))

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
  if (shape.target === '') return safeLine(shape.verb, LABEL_LIMIT)
  const named = PATH_FIELDS.has(shape.target) ? baseName(target) : (target.split('\n')[0] ?? '')
  return safeLine(`${shape.verb} ${named}`, LABEL_LIMIT)
}

export const outcomeOf = (answer: ToolAnswer): AgentMapOutcome => (answer.deny !== undefined || answer.isError ? 'failed' : 'passed')

export function plannedItems(call: ToolCall, answer: ToolAnswer): PlanItem[] | null {
  if (helperOf(call) || outcomeOf(answer) === 'failed' || call.tool !== 'TodoWrite' || !Array.isArray(call['todos'])) return null
  return call['todos'].map(entry => ({ title: safeLine(record(entry)['content'], TITLE_LIMIT), status: text(record(entry)['status']) }))
}
