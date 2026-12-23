import type { AgentMapJournal, AgentMapStatus } from '../types'
import { bigPicture, doing, fewWords, openingWords } from './plain'
import { isUnfinishedPlan } from './steps'

type Tone = 'success' | 'warning' | 'suggestion'
export type Standing = { word: string; tone: Tone; now: string }
export type StepView = {
  id: string
  title: string
  short: string
  status: AgentMapStatus
}
export type Mark = 'done' | 'now' | 'planned'

export const DONE_COLOR = '#2fa57a'

export const NEEDS_PERSON = 'Needs you'
const NOW_WORDS = 6
export const STEP_WORDS = 3

export const stepsOf = (journal: AgentMapJournal): StepView[] =>
  journal.steps.filter(step => step.title).map(({ id, title, status }) => ({ id, title, short: fewWords(title, STEP_WORDS), status }))

export const hasContent = (journal: AgentMapJournal, isWorking: boolean): boolean =>
  journal.steps.length > 0 || journal.question !== '' || (isWorking && journal.request !== '')

function doingOf(journal: AgentMapJournal): string {
  if (journal.steps.length > 0 && journal.steps.every(step => step.status === 'completed')) return 'Finishing up'
  const title = journal.steps.find(step => step.id === journal.currentStepId)?.title ?? ''
  const named = title && bigPicture(doing(title) || title, NOW_WORDS)
  return named || (journal.steps.length > 0 ? 'Working on it' : 'Reading your request')
}

function restingStanding(journal: AgentMapJournal): Standing {
  const resting = (word: string, tone: Tone, now: string): Standing => ({ word, tone, now })
  if (journal.ending === 'interrupted') return resting('Stopped', 'warning', 'Ended early')
  const plan = journal.steps.filter(step => step.title)
  const left = plan.filter(isUnfinishedPlan).length
  if (left) return resting('Paused', 'warning', `${left} of ${plan.length} steps left`)
  const added = plan.length ? `${plan.length} of ${plan.length} steps` : 'Nothing left to do'
  return resting('Done', 'success', added)
}

export function standingOf(journal: AgentMapJournal, isWorking: boolean): Standing {
  if (journal.question) return { word: NEEDS_PERSON, tone: 'warning', now: openingWords(journal.question, NOW_WORDS) }
  if (!isWorking) return restingStanding(journal)
  return { word: '', tone: 'suggestion', now: doingOf(journal) }
}
