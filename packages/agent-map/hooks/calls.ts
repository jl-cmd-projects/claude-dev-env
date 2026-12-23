import type { AgentMapKind, AgentMapOutcome } from '../types'
import { safeLine } from './text'

export type ToolCall = { tool?: unknown; tool_use_id?: unknown; agentId?: unknown } & Record<string, unknown>
export type ToolAnswer = { deny?: string; result?: unknown; text?: string; isError?: boolean; isReadOnly?: boolean }
export type PlanItem = { title: string; status: string }

const TITLE_LIMIT = 60
export const SENTENCE_LIMIT = 130

const KIND_BY_TOOL: Record<string, AgentMapKind> = {
  Read: 'look',
  Grep: 'look',
  Glob: 'look',
  WebFetch: 'look',
  WebSearch: 'look',
  Skill: 'look',
  Edit: 'change',
  Write: 'change',
  NotebookEdit: 'change',
  Agent: 'helper',
  Task: 'helper',
  Workflow: 'helper',
}
const UNDRAWN_TOOLS = new Set(['TaskCreate', 'TaskUpdate', 'TaskList', 'TaskGet', 'TodoWrite', 'ToolSearch', 'AskUserQuestion'])

const text = (held: unknown): string => (typeof held === 'string' ? held : '')
const record = (held: unknown): Record<string, unknown> => (typeof held === 'object' && held !== null ? (held as Record<string, unknown>) : {})

export const isDrawn = (call: ToolCall): boolean => !UNDRAWN_TOOLS.has(text(call.tool))

export const helperOf = (call: ToolCall): string => text(call.agentId)

export const kindAtStart = (call: ToolCall): AgentMapKind => KIND_BY_TOOL[text(call.tool)] ?? 'run'

export const kindAtEnd = (call: ToolCall, answer: ToolAnswer): AgentMapKind =>
  KIND_BY_TOOL[text(call.tool)] === undefined && answer.isReadOnly ? 'look' : kindAtStart(call)

export const outcomeOf = (answer: ToolAnswer): AgentMapOutcome => (answer.deny !== undefined || answer.isError ? 'failed' : 'passed')

export function plannedItems(call: ToolCall, answer: ToolAnswer): PlanItem[] | null {
  if (helperOf(call) || outcomeOf(answer) === 'failed' || call.tool !== 'TodoWrite' || !Array.isArray(call['todos'])) return null
  return call['todos'].map(entry => ({ title: safeLine(record(entry)['content'], TITLE_LIMIT), status: text(record(entry)['status']) }))
}
