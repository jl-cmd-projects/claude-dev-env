import type { Action, ActionKind } from '../types'
import { fewWords } from './plain.ts'
import { STEP_WORDS } from './view.ts'
import type { Mark, StepView } from './view.ts'

export type Part = { id: string; label: string; actions: readonly Action[] }
export type Run = { actions: readonly Action[] }
export type StepRow = { step: StepView; mark: Mark }

const HELPER_PREFIX = /^Helpers?: /
const VERBS: Record<ActionKind, string> = { look: 'Read', change: 'Edit', run: 'Run', helper: 'Use' }
const NOUNS: Record<string, string> = { 'Command line': 'commands', 'Automatic checks': 'checks', 'Version history': 'history', GitHub: 'GitHub' }

const nounOf = (place: string): string => NOUNS[place] ?? place.replace(/ folder$/, '').toLowerCase()
const partIdOf = (action: Action): string =>
  [action.stepId, action.kind, action.place, ...(action.place === 'Command line' ? [action.id] : [])].join('|')

export const shortLabel = (action: Action): string => fewWords(action.label.replace(HELPER_PREFIX, ''), STEP_WORDS)

function labelOfPart(actions: readonly Action[]): string {
  const [first] = actions
  if (!first) return ''
  const isAlike = actions.every(action => action.label === first.label)
  return isAlike ? shortLabel(first) : fewWords(`${VERBS[first.kind]} ${nounOf(first.place)}`, STEP_WORDS)
}

export const partsOf = (actions: readonly Action[]): Part[] =>
  [...new Set(actions.map(partIdOf))].map(id => {
    const held = actions.filter(action => partIdOf(action) === id)
    return { id, label: labelOfPart(held), actions: held }
  })

const continues = (earlier: Action | undefined, action: Action): boolean =>
  earlier !== undefined && action.kind !== 'helper' && earlier.kind === action.kind && (earlier.outcome === 'failed') === (action.outcome === 'failed')

export function runsOf(actions: readonly Action[]): Run[] {
  const runs: { actions: Action[] }[] = []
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
