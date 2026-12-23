import type { AgentMapAction, AgentMapJournal, AgentMapStep } from '../types'

type FreshAction = Omit<AgentMapAction, 'stepId' | 'outcome'>

export const EMPTY_JOURNAL: AgentMapJournal = {
  request: '',
  steps: [],
  actions: [],
  currentStepId: '',
  question: '',
  ending: 'none',
  serial: 0,
}

const ACTIONS_KEPT = 400
export const isUnfinishedPlan = (step: AgentMapStep): boolean => step.origin === 'plan' && step.title !== '' && step.status !== 'completed'

export const withAction = (journal: AgentMapJournal, isMeant: (action: AgentMapAction) => boolean, change: (action: AgentMapAction) => AgentMapAction): AgentMapJournal => ({
  ...journal,
  actions: journal.actions.map(action => (isMeant(action) ? change(action) : action)),
})

function onlyUnderWay(step: AgentMapStep, stepId: string): AgentMapStep {
  if (step.id === stepId) return { ...step, status: 'in_progress' }
  if (step.status !== 'in_progress') return step
  return { ...step, status: step.origin === 'grouped' ? 'completed' : 'paused' }
}

export const enter = (journal: AgentMapJournal, stepId: string): AgentMapJournal => ({
  ...journal,
  steps: journal.steps.map(step => onlyUnderWay(step, stepId)),
  currentStepId: stepId,
})

function openGrouped(journal: AgentMapJournal): AgentMapJournal {
  const serial = journal.serial + 1
  const opened: AgentMapStep = { id: `grouped:${serial}`, title: '', status: 'in_progress', origin: 'grouped' }
  const ahead = journal.steps.findIndex(isUnfinishedPlan)
  const steps = journal.steps.toSpliced(ahead === -1 ? journal.steps.length : ahead, 0, opened)
  return enter({ ...journal, serial, steps }, opened.id)
}

export function addAction(journal: AgentMapJournal, fresh: FreshAction): AgentMapJournal {
  const hasStep = journal.steps.some(step => step.id === journal.currentStepId)
  const placed = hasStep ? journal : openGrouped(journal)
  const action: AgentMapAction = { ...fresh, stepId: placed.currentStepId, outcome: 'running' }
  return { ...placed, actions: [...placed.actions, action].slice(-ACTIONS_KEPT) }
}
