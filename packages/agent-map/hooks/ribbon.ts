import type { Mark, StepView } from './view'

export type StepRow = { step: StepView; mark: Mark }

const isAhead = (step: StepView): boolean => step.status === 'pending' && step.actions.length === 0

export function rowsOf(steps: readonly StepView[], isWorking: boolean): { begun: StepRow[]; ahead: StepRow[] } {
  const markOf = (step: StepView): Mark => (step.status === 'completed' ? 'done' : isWorking && step.status === 'in_progress' ? 'now' : 'planned')
  const rows = steps.map(step => ({ step, mark: markOf(step) }))
  return { begun: rows.filter(row => !isAhead(row.step)), ahead: rows.filter(row => isAhead(row.step)) }
}
