import type { AgentMapAction } from '../types'
import { fewWords } from './plain'
import { STEP_WORDS } from './view'
import type { Mark, StepView } from './view'

export type Run = { actions: readonly AgentMapAction[] }
export type StepRow = { step: StepView; mark: Mark }

const HELPER_PREFIX = /^Helpers?: /
export const shortLabel = (action: AgentMapAction): string => fewWords(action.label.replace(HELPER_PREFIX, ''), STEP_WORDS)

const continues = (earlier: AgentMapAction | undefined, action: AgentMapAction): boolean =>
  earlier !== undefined && action.kind !== 'helper' && earlier.kind === action.kind && (earlier.outcome === 'failed') === (action.outcome === 'failed')

export function runsOf(actions: readonly AgentMapAction[]): Run[] {
  const runs: { actions: AgentMapAction[] }[] = []
  for (const [index, action] of actions.entries()) {
    const last = runs.at(-1)
    if (last && continues(actions[index - 1], action)) last.actions.push(action)
    else runs.push({ actions: [action] })
  }
  return runs
}

const isAhead = (step: StepView): boolean => step.status === 'pending' && step.actions.length === 0

export function rowsOf(steps: readonly StepView[], isWorking: boolean): { begun: StepRow[]; ahead: StepRow[] } {
  const markOf = (step: StepView): Mark => (step.status === 'completed' ? 'done' : isWorking && step.status === 'in_progress' ? 'now' : 'planned')
  const rows = steps.map(step => ({ step, mark: markOf(step) }))
  return { begun: rows.filter(row => !isAhead(row.step)), ahead: rows.filter(row => isAhead(row.step)) }
}
