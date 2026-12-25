import type { Action, RecordHelper, Journal, ActionOutcome, Setback } from '../types'
import { addAction, isHelpRunning, withAction } from './steps.ts'
import type { FreshAction } from './steps.ts'

type HelperStarted = { kind: 'helperStarted'; helperId: string; callId: string; parentId: string; name: string }
type HelperCalled = { kind: 'helperCalled'; helperId: string }
type HelperNamed = { kind: 'helperNamed'; helperId: string; name: string }
type HelperEnded = { kind: 'helperEnded'; helperId: string; outcome: ActionOutcome }
export type HelperEvent = HelperStarted | HelperCalled | HelperEnded | HelperNamed

const isHelpedBy = (helperId: string) => (action: Action): boolean => action.helpers.some(helper => helper.id === helperId)
const withRunning = (helpers: readonly RecordHelper[], helperId: string, isRunning: boolean): RecordHelper[] =>
  helpers.map(helper => (helper.id === helperId ? { ...helper, isRunning } : helper))

const WORST_FIRST: readonly ActionOutcome[] = ['failed', 'stopped']
export function outcomeWith(action: Pick<Action, 'helpers' | 'setbacks'>, settled: ActionOutcome): ActionOutcome {
  if (isHelpRunning(action)) return 'running'
  return WORST_FIRST.find(worst => action.setbacks.some(setback => setback.outcome === worst)) ?? settled
}

const setbacksBeside = (action: Action, id: string): Setback[] => action.setbacks.filter(setback => setback.id !== id)
export function withEnd(action: Action, id: string, outcome: ActionOutcome): Action {
  const others = setbacksBeside(action, id)
  const setbacks = outcome === 'passed' ? others : [...others, { id, outcome }]
  return { ...action, setbacks, outcome: outcomeWith({ ...action, setbacks }, outcome) }
}

const UNNAMED = 'Helper at work'
const labelFor = (name: string): string => (name ? `Helper: ${name}` : UNNAMED)
const isUnnamed = (action: Action): boolean => action.label === UNNAMED

const loneId = (helperId: string): string => `helper:${helperId}`
const loneHelper = (helperId: string, name: string): FreshAction => ({
  id: loneId(helperId),
  kind: 'helper',
  label: labelFor(name),
  place: 'Helpers',
  attempt: '',
  helpers: [{ id: helperId, isRunning: true }],
})

export function withHelper(journal: Journal, starter: Action, helperId: string): Journal {
  const noted = journal.actions.find(isHelpedBy(helperId))
  if (noted === starter || (noted && noted.id !== loneId(helperId))) return journal
  const helpers = [...starter.helpers, ...(noted?.helpers ?? [{ id: helperId, isRunning: true }])]
  const setbacks = [...starter.setbacks, ...(noted?.setbacks ?? [])]
  const settled = starter.outcome === 'running' ? 'running' : (noted?.outcome ?? starter.outcome)
  const joined = withAction(
    journal,
    action => action === starter,
    action => ({ ...action, helpers, setbacks, helperCalls: action.helperCalls + (noted?.helperCalls ?? 0), outcome: outcomeWith({ helpers, setbacks }, settled) }),
  )
  return { ...joined, actions: joined.actions.filter(action => action !== noted) }
}

const atWork = (journal: Journal, helperId: string, calls: number): Journal =>
  withAction(journal, isHelpedBy(helperId), action => ({
    ...action,
    helpers: withRunning(action.helpers, helperId, true),
    helperCalls: action.helperCalls + calls,
    setbacks: setbacksBeside(action, helperId),
    outcome: 'running',
  }))

export function helperStarted(journal: Journal, event: HelperStarted): Journal {
  const isMet = journal.actions.some(isHelpedBy(event.helperId))
  if (isMet && !event.callId) return atWork(helperNamed(journal, { ...event, kind: 'helperNamed' }), event.helperId, 0)
  const starter = journal.actions.find(action => (event.parentId ? isHelpedBy(event.parentId)(action) : action.id === event.callId))
  if (starter) return withHelper(journal, starter, event.helperId)
  return isMet ? helperNamed(journal, { ...event, kind: 'helperNamed' }) : addAction(journal, loneHelper(event.helperId, event.name))
}

export function helperCalled(journal: Journal, event: HelperCalled): Journal {
  const isKnown = journal.actions.some(isHelpedBy(event.helperId))
  return atWork(isKnown ? journal : addAction(journal, loneHelper(event.helperId, '')), event.helperId, 1)
}

export const helperNamed = (journal: Journal, event: HelperNamed): Journal =>
  withAction(
    journal,
    action => isUnnamed(action) && isHelpedBy(event.helperId)(action),
    action => ({ ...action, label: labelFor(event.name) }),
  )

export const helperEnded = (journal: Journal, event: HelperEnded): Journal =>
  withAction(journal, isHelpedBy(event.helperId), action =>
    withEnd({ ...action, helpers: withRunning(action.helpers, event.helperId, false) }, event.helperId, event.outcome),
  )
