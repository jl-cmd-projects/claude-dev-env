import type { AgentMapJournal } from '../types'
import { isFollowUp } from './plain'

export type JournalEvent =
  | { kind: 'prompted'; request: string; isCommand: boolean }
  | { kind: 'turnStarted' }
  | { kind: 'turnEnded'; question: string }

export const EMPTY_JOURNAL: AgentMapJournal = { request: '', question: '' }

function prompted(journal: AgentMapJournal, event: Extract<JournalEvent, { kind: 'prompted' }>): AgentMapJournal {
  if (!event.request || (journal.request && !event.isCommand && isFollowUp(event.request))) return { ...journal, question: '' }
  return { ...EMPTY_JOURNAL, request: event.request }
}

export function record(journal: AgentMapJournal, event: JournalEvent): AgentMapJournal {
  switch (event.kind) {
    case 'prompted':
      return prompted(journal, event)
    case 'turnStarted':
      return { ...journal, question: '' }
    case 'turnEnded':
      return { ...journal, question: event.question }
  }
}
