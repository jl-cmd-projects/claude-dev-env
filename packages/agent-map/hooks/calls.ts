import { safeLine } from './text'

export type ToolCall = { tool?: unknown; agentId?: unknown } & Record<string, unknown>
export type ToolAnswer = { deny?: string; isError?: boolean }
export type PlanItem = { title: string; status: string }

const TITLE_LIMIT = 60
export const SENTENCE_LIMIT = 130

const text = (held: unknown): string => (typeof held === 'string' ? held : '')
const record = (held: unknown): Record<string, unknown> => (typeof held === 'object' && held !== null ? (held as Record<string, unknown>) : {})

export function plannedItems(call: ToolCall, answer: ToolAnswer): PlanItem[] | null {
  if (call.agentId || answer.deny !== undefined || answer.isError || call.tool !== 'TodoWrite' || !Array.isArray(call['todos'])) return null
  return call['todos'].map(entry => ({ title: safeLine(record(entry)['content'], TITLE_LIMIT), status: text(record(entry)['status']) }))
}
