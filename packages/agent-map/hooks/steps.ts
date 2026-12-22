import type { AgentMapAction, AgentMapJournal, AgentMapStep } from '../types'

export type FreshAction = Omit<AgentMapAction, 'ask' | 'stepId' | 'report' | 'outcome' | 'helperCalls'>

export const EMPTY_JOURNAL: AgentMapJournal = {
  ask: 0,
  request: '',
  goal: '',
  adds: '',
  moves: [],
  now: { sentence: '', age: 0 },
  doing: '',
  steps: [],
  actions: [],
  currentStepId: '',
  learned: '',
  question: '',
  waitingFor: '',
  answer: '',
  ending: 'none',
  serial: 0,
}

const ACTIONS_KEPT = 400
const ACTIONS_KEPT_WHOLE = 100
const DETAIL_DROPPED = 'Older details are dropped to keep the map light.'

export const isUnfinishedPlan = (step: AgentMapStep): boolean => step.origin === 'plan' && step.title !== '' && step.status !== 'completed'

export const withStep = (journal: AgentMapJournal, id: string, change: Partial<AgentMapStep>): AgentMapJournal => ({
  ...journal,
  steps: journal.steps.map(step => (step.id === id ? { ...step, ...change } : step)),
})

export const withAction = (journal: AgentMapJournal, isMeant: (action: AgentMapAction) => boolean, change: (action: AgentMapAction) => AgentMapAction): AgentMapJournal => ({
  ...journal,
  actions: journal.actions.map(action => (isMeant(action) ? change(action) : action)),
})

function onlyUnderWay(step: AgentMapStep, stepId: string): AgentMapStep {
  if (step.id === stepId) return { ...step, status: 'in_progress' }
  if (step.status !== 'in_progress') return step
  return { ...step, status: step.origin === 'grouped' ? 'completed' : 'paused' }
}

export function enter(journal: AgentMapJournal, stepId: string): AgentMapJournal {
  const isStale = stepId !== journal.currentStepId && journal.now.age > 0
  return {
    ...journal,
    steps: journal.steps.map(step => onlyUnderWay(step, stepId)),
    currentStepId: stepId,
    now: isStale ? EMPTY_JOURNAL.now : journal.now,
    doing: stepId === journal.currentStepId ? journal.doing : '',
  }
}

export function openGrouped(journal: AgentMapJournal, title: string): AgentMapJournal {
  const serial = journal.serial + 1
  const opened: AgentMapStep = { id: `grouped:${serial}`, title, short: '', status: 'in_progress', origin: 'grouped', learned: '' }
  const ahead = journal.steps.findIndex(isUnfinishedPlan)
  const steps = journal.steps.toSpliced(ahead === -1 ? journal.steps.length : ahead, 0, opened)
  return enter({ ...journal, serial, steps }, opened.id)
}

function trimmed(actions: readonly AgentMapAction[]): AgentMapAction[] {
  const kept = actions.slice(-ACTIONS_KEPT)
  const firstWhole = kept.length - ACTIONS_KEPT_WHOLE
  return kept.map((action, index) => (index < firstWhole && action.detail !== DETAIL_DROPPED ? { ...action, detail: DETAIL_DROPPED, report: '' } : action))
}

export function addAction(journal: AgentMapJournal, fresh: FreshAction): AgentMapJournal {
  const hasStep = journal.steps.some(step => step.id === journal.currentStepId)
  const placed = hasStep ? journal : openGrouped(journal, '')
  const action: AgentMapAction = { ...fresh, ask: placed.ask, stepId: placed.currentStepId, report: '', outcome: 'running', helperCalls: 0 }
  return { ...placed, now: { ...placed.now, age: placed.now.age + 1 }, actions: trimmed([...placed.actions, action]) }
}
