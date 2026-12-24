import type { Action, Journal } from '../types'
import { bigPicture } from './plain.ts'
import { STEP_WORDS, actionsOf, stepMark, stepsOf, subjectOf } from './view.ts'
import type { Mark, Seen, StepView } from './view.ts'

type BaseMove = { id: string; label: string; mark: Mark; steps: readonly StepView[] }
export type MoveView = BaseMove & { segments: readonly Mark[] }
type Span = { label: string; steps: readonly StepView[] }

const PHASES = ['Reading', 'Building', 'Testing'] as const
const UNDERSTAND = 0
const MAKE = 1
const CHECK = 2
export const MOVES = PHASES.length

const isPlanStep = (step: { origin: string; title: string }): boolean => step.origin === 'plan' && step.title !== ''
export const isPlanned = (journal: Journal): boolean => journal.steps.some(isPlanStep)

const movedIds = (journal: Journal): Set<string> => new Set(journal.moves.flatMap(move => move.stepIds))

export function needsMoves(journal: Journal): boolean {
  if (!isPlanned(journal)) return journal.moves.length === 0
  const moved = movedIds(journal)
  return journal.steps.some(step => isPlanStep(step) && !moved.has(step.id))
}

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

function namedSpans(journal: Journal, steps: readonly StepView[]): Span[] {
  const held = journal.moves.map(({ label }) => ({ label, steps: [] as StepView[] }))
  let place = 0
  for (const step of steps) {
    const named = journal.moves.findIndex(move => move.stepIds.includes(step.id))
    place = named === -1 ? place : named
    held[place]?.steps.push(step)
  }
  return held.filter(span => span.steps.length > 0)
}

function plannedMoves(journal: Journal, isWorking: boolean): BaseMove[] {
  const steps = stepsOf(journal)
  const moved = movedIds(journal)
  const spans = steps.some(step => moved.has(step.id)) ? namedSpans(journal, steps) : evenSpans(steps)
  const isDone = (span: Span): boolean => span.steps.every(step => step.status === 'completed')
  const current = spans.findIndex(span => span.steps.some(step => step.status === 'in_progress'))
  const now = current === -1 ? spans.findIndex(span => !isDone(span)) : current
  return spans.map((span, index) => ({ ...span, id: String(index), mark: isWorking && index === now ? 'now' : isDone(span) ? 'done' : 'planned' }))
}

function phaseAfter(phase: number, action: Action): number {
  if (action.kind === 'change') return MAKE
  return action.kind === 'run' && phase !== UNDERSTAND ? CHECK : phase
}

function unplannedMoves(journal: Journal, isWorking: boolean): BaseMove[] {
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
    return { id: String(index), label: journal.moves[index]?.label || `${phase}: ${subject || 'your request'}`, mark, steps }
  })
}

const ATTENTION = ['needs', 'failed', 'waiting'] as const

function segmentsOf(journal: Journal, seen: Seen, move: BaseMove): Mark[] {
  if (move.steps.length === 0) return [move.mark]
  const underWay = move.steps.findIndex(step => step.status === 'in_progress')
  const current = Math.max(0, underWay === -1 ? move.steps.findIndex(step => step.status !== 'completed') : underWay)
  const isHere = move.steps.some(step => step.id === journal.currentStepId)
  const heard = isHere && move.mark !== 'done' ? seen : { ...seen, asks: false, waits: false }
  return move.steps.map((step, index) => {
    const mark = stepMark(journal, heard, step)
    if (move.mark === 'done' && (mark === 'planned' || mark === 'now')) return 'done'
    if (move.mark === 'now' && index === current && mark === 'planned') return 'now'
    return mark === 'now' && move.mark !== 'now' ? 'planned' : mark
  })
}

export function movesOf(journal: Journal, seen: Seen): MoveView[] {
  const moves = isPlanned(journal) ? plannedMoves(journal, seen.isWorking) : unplannedMoves(journal, seen.isWorking)
  return moves.map(move => {
    const segments = segmentsOf(journal, seen, move)
    return { ...move, segments, mark: ATTENTION.find(mark => segments.includes(mark)) ?? move.mark }
  })
}
