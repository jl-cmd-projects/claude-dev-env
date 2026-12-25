import type { OtherSession } from '../types'
import { clean, safeName } from './strip.ts'

export type SessionCall = { tool?: unknown } & Record<string, unknown>

const SENT_BY = /from-session=\\?"(session_\w+)/g
const ID = 'session_01[A-Za-z0-9]{22}'
const WORDS = String.raw`(?:(?!(?:and|then|or)\b)\w+\s+){0,5}?`
const LINK = String.raw`(?:\[[^\]\n]{0,60}\])?[(\x60]*(?:https?:\/\/[\w.\/-]*\/)?`
const NAMED = new RegExp(String.raw`\b${ID}\b`, 'g')
const REPORT_TO = new RegExp(String.raw`\breport\s+${WORDS}to\s+${WORDS}${LINK}(${ID})\b|\b(?:tell|notify|let)\s+${LINK}(${ID})[)\x60]*\s+(?:when|once|after|if|know)\b`, 'gi')
const PARENT = /"parent_session_id":\s*"(session_\w+)"/g
const ROW = /"id":\s*"(session_\w+)"/g
const RAN_OUT = /SESSION_STATUS_BUCKET_(?:COMPLETED|FAILED|REVIEW_READY)|SESSION_STATUS_ARCHIVED/
const RUNS = /SESSION_STATUS_BUCKET_(?:WORKING|BLOCKED)/

const text = (value: unknown): string => (typeof value === 'string' ? value : '')

function put(held: readonly OtherSession[], next: OtherSession): readonly OtherSession[] {
  return held.some(each => each.id === next.id) ? held.map(each => (each.id === next.id ? next : each)) : [...held, next]
}

function marked(held: readonly OtherSession[], id: string, isBusy: boolean): readonly OtherSession[] {
  return held.map(each => (each.id === id && !(isBusy && (each.isAsker || each.isToldOnly)) ? { ...each, isBusy } : each))
}

function withStatus(held: readonly OtherSession[], answer: string): readonly OtherSession[] {
  const rows = [...answer.matchAll(ROW)]
  return rows.reduce((kept, row, index) => {
    const said = answer.slice(row.index, rows[index + 1]?.index)
    return RAN_OUT.test(said) ? marked(kept, row[1]!, false) : RUNS.test(said) ? marked(kept, row[1]!, true) : kept
  }, held)
}

function withQuiet(held: readonly OtherSession[], ids: readonly string[], isAsker: boolean): readonly OtherSession[] {
  const fresh = [...new Set(ids)].filter(id => !held.some(each => each.id === id))
  return fresh.length > 0 ? [...held, ...fresh.map(id => ({ id, name: '', isBusy: false, isAsker }))] : held
}

const withAskers = (held: readonly OtherSession[], ids: readonly string[]): readonly OtherSession[] => withQuiet(held, ids, true)

const withReportsTo = (held: readonly OtherSession[], ids: readonly string[]): readonly OtherSession[] =>
  withQuiet(held, ids, false).map(each => (ids.includes(each.id) ? { ...each, isToldOnly: true } : each))

const toldToReport = (said: string): string[] => [...said.matchAll(REPORT_TO)].map(match => match[1] ?? match[2]!)

export const isFromSession = (said: string): boolean => said.trimStart().startsWith('<cross-session-message ')

/** What is known of the other sessions once this session has heard `said`: a sender is quiet, and a new sender or a session it is told to report to is not one to wait on. */
export function heard(held: readonly OtherSession[], said: string): readonly OtherSession[] {
  const senders = [...said.matchAll(SENT_BY)].map(match => match[1]!)
  const quiet = senders.reduce((kept, id) => marked(kept, id, false), held)
  return withReportsTo(withAskers(quiet, senders), toldToReport(said))
}

/** What is known of the other sessions once the person has written `said`: a session they want a report sent to is not one to wait on, and one they name in any other way is again. */
export function askedToReport(held: readonly OtherSession[], said: string): readonly OtherSession[] {
  const reports = toldToReport(said)
  const named = [...said.matchAll(NAMED)].map(match => match[0])
  return withReportsTo(held.map(each => (each.isToldOnly && named.includes(each.id) ? { ...each, isToldOnly: false } : each)), reports)
}

/** What is known of the other sessions once a tool call has answered. */
export function afterCall(held: readonly OtherSession[], call: SessionCall, answer: string): readonly OtherSession[] {
  const tool = text(call.tool)
  const id = text(call['session_id'])
  if (tool === 'ReadNotifications') return heard(held, answer)
  if (tool.endsWith('__create_session')) {
    const made = [...answer.matchAll(ROW)][0]?.[1]
    return made ? put(held, { id: made, name: clean(safeName(text(call['title']))), isBusy: text(call['prompt']) !== '', isAsker: false }) : held
  }
  if (tool.endsWith('__send_message') && id.startsWith('session_')) {
    return held.some(each => each.id === id) ? marked(held, id, true) : [...held, { id, name: '', isBusy: true, isAsker: false }]
  }
  if (tool.endsWith('__archive_session') || tool.endsWith('__interrupt_session')) return marked(held, id, false)
  if (tool.endsWith('__get_session')) return withAskers(withStatus(held, answer), id ? [] : [...answer.matchAll(PARENT)].map(match => match[1]!))
  if (tool.endsWith('__list_sessions')) return withStatus(held, answer)
  return held
}

const isAway = (task: unknown): boolean => (task as { type?: unknown } | null)?.type === 'session'

export const withSessions = (tasks: readonly unknown[], held: readonly OtherSession[]): unknown[] => [
  ...tasks.filter(task => !isAway(task)),
  ...held.filter(each => each.isBusy).map(each => ({ type: 'session', description: each.name })),
]
