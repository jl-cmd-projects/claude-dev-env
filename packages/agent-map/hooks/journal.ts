import type { AgentMapJournal, AgentMapStatus, AgentMapStep } from '../types'
import type { PlanItem } from './calls'
import { isFollowUp } from './plain'
import { EMPTY_JOURNAL, enter, isUnfinishedPlan } from './steps'

export type JournalEvent =
  | { kind: 'planned'; items: readonly PlanItem[] }
  | { kind: 'prompted'; request: string; isCommand: boolean }
  | { kind: 'turnStarted' }
  | { kind: 'turnEnded'; isAnswered: boolean; question: string }

const isStatus = (word: string): word is AgentMapStatus => word === 'pending' || word === 'in_progress' || word === 'completed'
const statusFrom = (word: string, fallback: AgentMapStatus): AgentMapStatus => (isStatus(word) ? word : fallback)

function pairs(old: readonly AgentMapStep[], items: readonly PlanItem[]): (AgentMapStep | undefined)[] {
  const unclaimed = new Set(old)
  const claim = (step: AgentMapStep | undefined): AgentMapStep | undefined => (step && unclaimed.delete(step) ? step : undefined)
  const byWords = items.map(planItem => claim(old.find(step => step.title === planItem.title && unclaimed.has(step))))
  return byWords.map((step, index) => step ?? (old.length === items.length ? claim(old[index]) : undefined))
}

function planned(journal: AgentMapJournal, items: readonly PlanItem[]): AgentMapJournal {
  const paired = pairs(journal.steps, items)
  const plan = items.map((planItem, index): AgentMapStep => {
    const before = paired[index]
    return {
      id: before?.id ?? `plan:${journal.serial + index + 1}`,
      title: planItem.status === 'deleted' ? '' : planItem.title,
      status: statusFrom(planItem.status, 'pending'),
    }
  })
  const listed = { ...journal, serial: journal.serial + items.length, steps: plan }
  const underWay = plan.filter(step => step.status === 'in_progress')
  const active = underWay.find(step => step.id === journal.currentStepId) ?? underWay[0]
  return active ? enter(listed, active.id) : listed
}

function prompted(journal: AgentMapJournal, event: Extract<JournalEvent, { kind: 'prompted' }>): AgentMapJournal {
  if (!event.request || (journal.request && !event.isCommand && isFollowUp(event.request))) return { ...journal, question: '' }
  const isUnfinished = journal.steps.some(isUnfinishedPlan)
  return {
    ...EMPTY_JOURNAL,
    serial: journal.serial,
    request: event.request,
    steps: isUnfinished ? journal.steps : [],
    currentStepId: isUnfinished ? journal.currentStepId : '',
  }
}

function turnStarted(journal: AgentMapJournal): AgentMapJournal {
  const isMidPlan = journal.steps.some(step => step.id === journal.currentStepId && step.status === 'in_progress')
  return { ...journal, currentStepId: isMidPlan ? journal.currentStepId : '', ending: 'none', question: '' }
}

export function record(journal: AgentMapJournal, event: JournalEvent): AgentMapJournal {
  switch (event.kind) {
    case 'planned':
      return planned(journal, event.items)
    case 'prompted':
      return prompted(journal, event)
    case 'turnStarted':
      return turnStarted(journal)
    case 'turnEnded':
      return { ...journal, ending: event.isAnswered ? 'finished' : 'interrupted', question: event.question }
  }
}
