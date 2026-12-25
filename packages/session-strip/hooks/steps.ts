import type { Action, Journal, RecordStep } from '../types'
import type { Listed } from './calls.ts'

export type FreshAction = Omit<Action, 'ask' | 'stepId' | 'outcome' | 'helperCalls' | 'setbacks'>

export const EMPTY_JOURNAL: Journal = {
  ask: 0,
  request: '',
  goal: '',
  asked: '',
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
  ending: 'none',
  serial: 0,
}

const ACTIONS_KEPT = 400
export const isUnfinishedPlan = (step: RecordStep): boolean => step.origin === 'plan' && step.title !== '' && step.status !== 'completed'

export const isLeftOver = (step: RecordStep): boolean => step.isFromBefore === true && step.status === 'completed'

const TASK = 'task:'
export const TODO_LIST = 'todo:'
export const APP_PLAN = 'plan:'
export const taskStepId = (id: string): string => `${TASK}${id}`
export const isTask = (step: { id: string }): boolean => step.id.startsWith(TASK)
export const isFromApp = (step: { id: string }): boolean => step.id.startsWith(APP_PLAN)

export const isInHand = (journal: Journal, step: RecordStep): boolean => step.status === 'in_progress' || (step.status === 'paused' && step.id === journal.currentStepId)

export const isSetAside = (step: RecordStep): boolean => Boolean(step.aside)

export const planIn = (journal: Journal): Listed[] =>
  journal.steps.filter(step => step.origin === 'plan' && step.aside !== 'before').map(step => ({ id: step.id, title: step.title, status: isInHand(journal, step) && !isSetAside(step) ? 'in_progress' : step.status }))

export const withStep = (journal: Journal, id: string, change: Partial<RecordStep>): Journal => ({
  ...journal,
  steps: journal.steps.map(step => (step.id === id ? { ...step, ...change } : step)),
})

export const withAction = (journal: Journal, isMeant: (action: Action) => boolean, change: (action: Action) => Action): Journal => ({
  ...journal,
  actions: journal.actions.map(action => (isMeant(action) ? change(action) : action)),
})

const withoutLastAsk = (step: RecordStep): RecordStep => (step.isFromLastAsk ? { ...step, isFromLastAsk: false } : step)

function onlyUnderWay(step: RecordStep, stepId: string): RecordStep {
  if (step.id === stepId) return { ...withoutLastAsk(step), status: 'in_progress' }
  if (step.status !== 'in_progress') return step
  return { ...step, status: step.origin === 'grouped' ? 'completed' : 'paused' }
}

function interruptedBy(journal: Journal, step: RecordStep, stepId: string): boolean {
  if (stepId !== '' && !isTask({ id: stepId })) return false
  const isPutDown = step.id === journal.currentStepId && step.origin === 'plan' && !isTask(step) && isInHand(journal, step)
  return step.isInterrupted === true || (stepId !== '' && isPutDown)
}

function withInterrupted({ isInterrupted: _, ...step }: RecordStep, isInterrupted: boolean): RecordStep {
  return isInterrupted ? { ...step, isInterrupted } : step
}

export function enter(journal: Journal, stepId: string): Journal {
  const isStale = stepId !== journal.currentStepId && journal.now.age > 0
  return {
    ...journal,
    steps: journal.steps.map(step => withInterrupted(onlyUnderWay(step, stepId), interruptedBy(journal, step, stepId))),
    currentStepId: stepId,
    now: isStale ? EMPTY_JOURNAL.now : journal.now,
    doing: stepId === journal.currentStepId ? journal.doing : '',
  }
}

export function openGrouped(journal: Journal, title: string): Journal {
  const serial = journal.serial + 1
  const opened: RecordStep = { id: `grouped:${serial}`, title, short: '', status: 'in_progress', origin: 'grouped', learned: '' }
  const ahead = journal.steps.findIndex(isUnfinishedPlan)
  const steps = journal.steps.toSpliced(ahead === -1 ? journal.steps.length : ahead, 0, opened)
  return enter({ ...journal, serial, steps }, opened.id)
}

export const isHelpRunning = (action: Pick<Action, 'helpers'>): boolean => action.helpers.some(helper => helper.isRunning)
const withinLimit = (actions: readonly Action[]): Action[] => actions.filter((action, index) => index >= actions.length - ACTIONS_KEPT || isHelpRunning(action))

export function addAction(journal: Journal, fresh: FreshAction): Journal {
  const isInStep = journal.steps.some(step => step.id === journal.currentStepId && step.status !== 'completed')
  const placed = isInStep ? journal : openGrouped(journal, '')
  const action: Action = { ...fresh, ask: placed.ask, stepId: placed.currentStepId, outcome: 'running', helperCalls: 0, setbacks: [] }
  return { ...placed, now: { ...placed.now, age: placed.now.age + 1 }, actions: withinLimit([...placed.actions.filter(held => held.id !== action.id), action]) }
}
