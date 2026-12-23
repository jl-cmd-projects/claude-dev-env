import type { AgentMapJournal } from '../types'
import { openingWords } from './plain'

type Tone = 'warning' | 'suggestion'
export type Standing = { word: string; tone: Tone; now: string }

export const NEEDS_PERSON = 'Needs you'
const NOW_WORDS = 6

export const hasContent = (journal: AgentMapJournal, isWorking: boolean): boolean => journal.question !== '' || (isWorking && journal.request !== '')

export function standingOf(journal: AgentMapJournal): Standing {
  if (journal.question) return { word: NEEDS_PERSON, tone: 'warning', now: openingWords(journal.question, NOW_WORDS) }
  return { word: '', tone: 'suggestion', now: 'Reading your request' }
}
