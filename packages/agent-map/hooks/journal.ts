import type { AgentMapJournal, AgentMapKind, AgentMapOutcome, AgentMapStatus, AgentMapStep } from '../types'
import type { PlanItem } from './calls'
import { isFollowUp } from './plain'
import { EMPTY_JOURNAL, addAction, enter, isUnfinishedPlan, withAction, withStep } from './steps'

export type JournalEvent =
  | { kind: 'planned'; items: readonly PlanItem[] }
  | { kind: 'prompted'; goal: string; request: string; isCommand: boolean }
  | { kind: 'turnStarted' }
  | { kind: 'turnEnded'; isAnswered: boolean; question: string }
  | { kind: 'actionStarted'; id: string; shape: AgentMapKind; label: string }
  | { kind: 'actionEnded'; id: string; shape: AgentMapKind; outcome: AgentMapOutcome }
  | { kind: 'said'; intention: string; learned: string }

export const LEARNED_LIMIT = 140

const isStatus = (word: string): word is AgentMapStatus => word === 'pending' || word === 'in_progress' || word === 'completed'
const statusFrom = (word: string, fallback: AgentMapStatus): AgentMapStatus => (isStatus(word) ? word : fallback)

function pairs(old: readonly AgentMapStep[], items: readonly PlanItem[]): (AgentMapStep | undefined)[] {
  const unclaimed = new Set(old)
  const claim = (step: AgentMapStep | undefined): AgentMapStep | undefined => (step && unclaimed.delete(step) ? step : undefined)
  const byWords = items.map(planItem => claim(old.find(step => step.title === planItem.title && unclaimed.has(step))))
  return byWords.map((step, index) => step ?? (old.length === items.length ? claim(old[index]) : undefined))
}

function besideHistory(journal: AgentMapJournal, plan: readonly AgentMapStep[]): AgentMapStep[] {
  const planIds = new Set(plan.map(step => step.id))
  const isWorkedOn = (step: AgentMapStep): boolean => journal.actions.some(action => action.stepId === step.id)
  const followers = new Map<string, AgentMapStep[]>()
  let anchor = ''
  for (const step of journal.steps) {
    if (planIds.has(step.id)) anchor = step.id
    else if (step.origin !== 'plan' || isWorkedOn(step)) {
      const kept: AgentMapStep = step.origin === 'plan' ? { ...step, origin: 'past', status: 'completed' } : step
      followers.set(anchor, [...(followers.get(anchor) ?? []), kept])
    }
  }
  return [...(followers.get('') ?? []), ...plan.flatMap(step => [step, ...(followers.get(step.id) ?? [])])]
}

function planned(journal: AgentMapJournal, items: readonly PlanItem[]): AgentMapJournal {
  const paired = pairs(journal.steps.filter(step => step.origin === 'plan'), items)
  const plan = items.map((planItem, index): AgentMapStep => {
    const before = paired[index]
    return {
      id: before?.id ?? `plan:${journal.serial + index + 1}`,
      title: planItem.status === 'deleted' ? '' : planItem.title,
      status: statusFrom(planItem.status, 'pending'),
      origin: 'plan',
      learned: before?.learned ?? '',
    }
  })
  const listed = { ...journal, serial: journal.serial + items.length, steps: besideHistory(journal, plan) }
  const underWay = plan.filter(step => step.status === 'in_progress')
  const active = underWay.find(step => step.id === journal.currentStepId) ?? underWay[0]
  return active ? enter(listed, active.id) : listed
}

const learn = (journal: AgentMapJournal, stepId: string, learned: string): AgentMapJournal =>
  learned ? { ...withStep(journal, stepId, { learned }), learned } : journal

const actionEnded = (journal: AgentMapJournal, event: Extract<JournalEvent, { kind: 'actionEnded' }>): AgentMapJournal =>
  withAction(
    journal,
    action => action.id === event.id,
    action => ({ ...action, kind: event.shape, outcome: event.outcome }),
  )

function prompted(journal: AgentMapJournal, event: Extract<JournalEvent, { kind: 'prompted' }>): AgentMapJournal {
  if (!event.goal || (journal.goal && !event.isCommand && isFollowUp(event.goal))) return { ...journal, question: '' }
  const steps = journal.steps.some(isUnfinishedPlan) ? journal.steps.filter(step => step.origin !== 'grouped') : []
  const keptIds = new Set(steps.map(step => step.id))
  return {
    ...EMPTY_JOURNAL,
    serial: journal.serial,
    request: event.request,
    goal: event.goal,
    steps,
    actions: journal.actions.filter(action => keptIds.has(action.stepId) || action.outcome === 'running'),
    currentStepId: keptIds.has(journal.currentStepId) ? journal.currentStepId : '',
  }
}

function turnStarted(journal: AgentMapJournal): AgentMapJournal {
  const current = journal.steps.find(step => step.id === journal.currentStepId)
  const isMidPlan = current?.origin === 'plan' && current.status === 'in_progress'
  return { ...journal, currentStepId: isMidPlan ? journal.currentStepId : '', now: EMPTY_JOURNAL.now, ending: 'none', question: '' }
}

function turnEnded(journal: AgentMapJournal, event: Extract<JournalEvent, { kind: 'turnEnded' }>): AgentMapJournal {
  const settled = withAction(
    journal,
    action => action.outcome === 'running',
    action => ({ ...action, outcome: 'stopped' }),
  )
  const steps = settled.steps.map((step): AgentMapStep => (step.origin === 'grouped' && step.status === 'in_progress' ? { ...step, status: 'completed' } : step))
  return { ...settled, steps, ending: event.isAnswered ? 'finished' : 'interrupted', question: event.question }
}

function said(journal: AgentMapJournal, event: Extract<JournalEvent, { kind: 'said' }>): AgentMapJournal {
  const learned = learn(journal, journal.currentStepId, event.learned)
  return event.intention ? { ...learned, now: { sentence: event.intention, age: 0 } } : learned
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
      return turnEnded(journal, event)
    case 'actionStarted':
      return addAction(journal, { id: event.id, kind: event.shape, label: event.label })
    case 'actionEnded':
      return actionEnded(journal, event)
    case 'said':
      return said(journal, event)
  }
}
