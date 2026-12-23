import type { AgentMapJournal } from '../types'
import { bigPicture } from './plain'
import { STEP_WORDS, stepsOf } from './view'
import type { Mark, StepView } from './view'

export type MoveView = { id: string; label: string; mark: Mark; steps: readonly StepView[] }
type Span = { label: string; steps: readonly StepView[] }

const MOVES = 3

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

export function movesOf(journal: AgentMapJournal, isWorking: boolean): MoveView[] {
  const steps = stepsOf(journal)
  const spans = evenSpans(steps)
  const isDone = (span: Span): boolean => span.steps.every(step => step.status === 'completed')
  const current = spans.findIndex(span => span.steps.some(step => step.status === 'in_progress'))
  const now = current === -1 ? spans.findIndex(span => !isDone(span)) : current
  return spans.map((span, index) => ({ ...span, id: String(index), mark: isWorking && index === now ? 'now' : isDone(span) ? 'done' : 'planned' }))
}

export function stepMarksOf(move: MoveView): Mark[] {
  if (move.mark === 'done' || move.steps.length === 0) return move.steps.length ? move.steps.map(() => move.mark) : [move.mark]
  const underWay = move.steps.findIndex(step => step.status === 'in_progress')
  const current = underWay === -1 ? move.steps.findIndex(step => step.status !== 'completed') : underWay
  return move.steps.map((step, index) => (move.mark === 'now' && index === Math.max(0, current) ? 'now' : step.status === 'completed' ? 'done' : 'planned'))
}
