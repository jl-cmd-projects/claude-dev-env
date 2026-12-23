import type { AgentMapAction, AgentMapHelper, AgentMapJournal, AgentMapOutcome } from '../types'
import { addAction, withAction } from './steps'
import type { FreshAction } from './steps'

type HelperStarted = { kind: 'helperStarted'; helperId: string; callId: string; parentId: string; name: string }
type HelperCalled = { kind: 'helperCalled'; helperId: string }
type HelperNamed = { kind: 'helperNamed'; helperId: string; name: string }
type HelperEnded = { kind: 'helperEnded'; helperId: string; outcome: AgentMapOutcome }
export type HelperEvent = HelperStarted | HelperCalled | HelperEnded | HelperNamed

const isHelpedBy = (helperId: string) => (action: AgentMapAction): boolean => action.helpers.some(helper => helper.id === helperId)
const withRunning = (helpers: readonly AgentMapHelper[], helperId: string, isRunning: boolean): AgentMapHelper[] =>
  helpers.map(helper => (helper.id === helperId ? { ...helper, isRunning } : helper))

const UNNAMED = 'Helper at work'
export const isUnnamed = (action: AgentMapAction): boolean => action.label === UNNAMED

const loneHelper = (helperId: string, name: string): FreshAction => ({
  id: `helper:${helperId}`,
  kind: 'helper',
  label: name ? `Helper: ${name}` : UNNAMED,
  doing: 'Waiting for a helper',
  place: 'Helpers',
  attempt: '',
  helpers: [{ id: helperId, isRunning: true }],
})

export function helperStarted(journal: AgentMapJournal, event: HelperStarted): AgentMapJournal {
  const noted = journal.actions.find(isHelpedBy(event.helperId))
  const starter = journal.actions.find(action => (event.parentId ? isHelpedBy(event.parentId)(action) : action.id === event.callId))
  if (!starter) return noted ? journal : addAction(journal, loneHelper(event.helperId, event.name))
  if (noted === starter) return journal
  const joined = withAction(
    journal,
    action => action === starter,
    action => ({
      ...action,
      helpers: [...action.helpers, ...(noted?.helpers ?? [{ id: event.helperId, isRunning: true }])],
      helperCalls: action.helperCalls + (noted?.helperCalls ?? 0),
    }),
  )
  return { ...joined, actions: joined.actions.filter(action => action !== noted) }
}

export function helperCalled(journal: AgentMapJournal, event: HelperCalled): AgentMapJournal {
  const isKnown = journal.actions.some(isHelpedBy(event.helperId))
  return withAction(isKnown ? journal : addAction(journal, loneHelper(event.helperId, '')), isHelpedBy(event.helperId), action => ({
    ...action,
    helpers: withRunning(action.helpers, event.helperId, true),
    helperCalls: action.helperCalls + 1,
    outcome: 'running',
  }))
}

export const helperNamed = (journal: AgentMapJournal, event: HelperNamed): AgentMapJournal =>
  withAction(
    journal,
    action => isUnnamed(action) && isHelpedBy(event.helperId)(action),
    action => ({ ...action, label: `Helper: ${event.name}` }),
  )

export const helperEnded = (journal: AgentMapJournal, event: HelperEnded): AgentMapJournal =>
  withAction(journal, isHelpedBy(event.helperId), action => {
    const helpers = withRunning(action.helpers, event.helperId, false)
    const isAnyRunning = helpers.some(helper => helper.isRunning)
    return { ...action, helpers, outcome: isAnyRunning ? 'running' : event.outcome }
  })
