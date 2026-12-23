import type { AgentMapAction, AgentMapJournal } from '../types'
import { bigPicture } from './plain'
import { STEP_WORDS, actionsOf, stepsOf, subjectOf } from './view'
import type { Mark, StepView } from './view'

export type MoveView = { id: string; label: string; mark: Mark; steps: readonly StepView[] }
type Span = { label: string; steps: readonly StepView[] }

const PHASES = ['Reading', 'Building', 'Testing'] as const
const UNDERSTAND = 0
const MAKE = 1
const CHECK = 2
const MOVES = PHASES.length

const isPlanStep = (step: { origin: string; title: string }): boolean => step.origin === 'plan' && step.title !== ''
const isPlanned = (journal: AgentMapJournal): boolean => journal.steps.some(isPlanStep)

function spokenFor(steps: readonly StepView[]): string {
  const current = steps.find(step => step.status === 'in_progress') ?? steps.find(step => step.status !== 'completed') ?? steps.at(-1)
  return bigPicture(current?.title ?? '', STEP_WORDS) || current?.short || ''
}

function evenSpans(steps: readonly StepView[]): Span[] {
  const count = Math.min(MOVES, steps.length)
  return Array.from({ length: count }, (_, index) => {
    const held = steps.slice(Math.round((index * steps.length) / count), Math.round(((index + 1) * steps.length) / count))
    return { label: spokenFor(held), steps: held }
  })
}

function plannedMoves(journal: AgentMapJournal, isWorking: boolean): MoveView[] {
  const steps = stepsOf(journal)
  const spans = evenSpans(steps)
  const isDone = (span: Span): boolean => span.steps.every(step => step.status === 'completed')
  const current = spans.findIndex(span => span.steps.some(step => step.status === 'in_progress'))
  const now = current === -1 ? spans.findIndex(span => !isDone(span)) : current
  return spans.map((span, index) => ({ ...span, id: String(index), mark: isWorking && index === now ? 'now' : isDone(span) ? 'done' : 'planned' }))
}

function phaseAfter(phase: number, action: AgentMapAction): number {
  if (action.kind === 'change') return MAKE
  return action.kind === 'run' && phase !== UNDERSTAND ? CHECK : phase
}

function unplannedMoves(journal: AgentMapJournal, isWorking: boolean): MoveView[] {
  const phaseById = new Map<string, number>()
  let now = UNDERSTAND
  for (const action of actionsOf(journal)) {
    now = phaseAfter(now, action)
    phaseById.set(action.id, now)
  }
  const all = stepsOf(journal)
  const subject = subjectOf(journal)
  return PHASES.map((phase, index) => {
    const steps = all
      .map(step => ({ ...step, actions: step.actions.filter(action => phaseById.get(action.id) === index) }))
      .filter(step => step.actions.length > 0)
    const mark: Mark = isWorking && index === now ? 'now' : index <= now && steps.length ? 'done' : 'planned'
    return { id: String(index), label: subject && index === now ? `${phase}: ${subject}` : phase, mark, steps }
  })
}

export const movesOf = (journal: AgentMapJournal, isWorking: boolean): MoveView[] =>
  isPlanned(journal) ? plannedMoves(journal, isWorking) : unplannedMoves(journal, isWorking)

export function stepMarksOf(move: MoveView): Mark[] {
  if (move.mark === 'done' || move.steps.length === 0) return move.steps.length ? move.steps.map(() => move.mark) : [move.mark]
  const underWay = move.steps.findIndex(step => step.status === 'in_progress')
  const current = underWay === -1 ? move.steps.findIndex(step => step.status !== 'completed') : underWay
  return move.steps.map((step, index) => (move.mark === 'now' && index === Math.max(0, current) ? 'now' : step.status === 'completed' ? 'done' : 'planned'))
}

export const moveHolding = (journal: AgentMapJournal, actionId: string): string =>
  movesOf(journal, true).find(move => move.steps.some(step => step.actions.some(action => action.id === actionId)))?.id ?? ''
