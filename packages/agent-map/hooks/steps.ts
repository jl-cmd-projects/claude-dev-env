import type { AgentMapJournal, AgentMapStep } from '../types'

export const EMPTY_JOURNAL: AgentMapJournal = {
  request: '',
  steps: [],
  currentStepId: '',
  question: '',
  ending: 'none',
  serial: 0,
}

export const isUnfinishedPlan = (step: AgentMapStep): boolean => step.title !== '' && step.status !== 'completed'

function onlyUnderWay(step: AgentMapStep, stepId: string): AgentMapStep {
  if (step.id === stepId) return { ...step, status: 'in_progress' }
  return step.status === 'in_progress' ? { ...step, status: 'paused' } : step
}

export const enter = (journal: AgentMapJournal, stepId: string): AgentMapJournal => ({
  ...journal,
  steps: journal.steps.map(step => onlyUnderWay(step, stepId)),
  currentStepId: stepId,
})
