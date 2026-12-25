import type { Action, Journal } from '../types'
import { specificWords } from './plain.ts'
import { STEP_WORDS, actionsOf, givenName, planOf, stepsOf } from './view.ts'
import type { Mark, StepView } from './view.ts'

export type MoveView = { id: string; label: string; mark: Mark; steps: readonly StepView[] }
type Span = { label: string; steps: readonly StepView[] }

export const ACTS = ['Understand the request', 'Make the change', 'Check it works'] as const
const UNDERSTAND = 0
const MAKE = 1
const CHECK = 2
const WHOLE = 'The whole job'
const PARTS = ['First part', 'Next part', 'Last part'] as const
const CHECKS = /\b(?:audit|check|lint|mypy|prove|pytest|screenshot|smoke|spec|suite|test|tsc|typecheck|validate|verify|vitest)(?:s|e?d|ing)?\b/i
const LOOKS = /^(?:compare|count|describe|examine|explain|fetch|find|get|inspect|list|look|measure|open|print|query|read|search|see|show|view|wait|watch)\b/i
const SENDS = /^(?:commit|deploy|install|merge|publish|push|send)\b/i
export const MOVES = ACTS.length

export const isPlanned = (journal: Journal): boolean => planOf(journal).length > 0

const movedIds = (journal: Journal): Set<string> => new Set(journal.moves.flatMap(move => move.stepIds))

export function needsMoves(journal: Journal): boolean {
  if (!isPlanned(journal)) return journal.moves.length === 0
  const moved = movedIds(journal)
  return planOf(journal).some(step => !moved.has(step.id))
}

function currentIn(steps: readonly StepView[]): number {
  const underWay = steps.findIndex(step => step.status === 'in_progress')
  return underWay === -1 ? steps.findIndex(step => step.status !== 'completed') : underWay
}

function namedFrom(steps: readonly StepView[], planIds: ReadonlySet<string>, taken: readonly string[]): string {
  const inPlan = steps.filter(step => planIds.has(step.id))
  const planned = inPlan.length > 0 ? inPlan : steps
  const spoken = planned[currentIn(planned)] ?? planned.at(-1)
  return [spoken, ...planned].map(step => givenName(step?.title ?? '', STEP_WORDS)).find(label => label && !taken.includes(label)) ?? ''
}

function spansOf(labels: readonly string[], steps: readonly StepView[], placeOf: (step: StepView) => number): Span[] {
  const held = labels.map(label => ({ label, steps: [] as StepView[] }))
  let place = 0
  for (const step of steps) {
    const own = placeOf(step)
    place = own === -1 ? place : Math.min(own, held.length - 1)
    held[place]?.steps.push(step)
  }
  return held.filter(span => span.steps.length > 0)
}

function evenSpans(steps: readonly StepView[], planIds: ReadonlySet<string>): Span[] {
  const planned = steps.filter(step => planIds.has(step.id))
  const count = Math.min(MOVES, planned.length)
  const ends = Array.from({ length: count }, (_, index) => Math.round(((index + 1) * planned.length) / count))
  const places = new Map<StepView, number>()
  let passed = 0
  for (const step of steps) {
    places.set(step, ends.findIndex(end => passed < end))
    if (planIds.has(step.id)) passed += 1
  }
  return spansOf(ends.map(() => ''), steps, step => places.get(step) ?? -1)
}

function namedSpans(journal: Journal, steps: readonly StepView[]): Span[] {
  const labels = journal.moves.slice(0, MOVES).map(({ label }) => givenName(label, STEP_WORDS))
  return spansOf(labels, steps, step => journal.moves.findIndex(move => move.stepIds.includes(step.id)))
}

const partName = (index: number, count: number): string => (count === 1 ? WHOLE : (PARTS[index === count - 1 ? PARTS.length - 1 : Math.min(index, 1)] ?? ''))

function plannedMoves(journal: Journal, isWorking: boolean): MoveView[] {
  const moved = movedIds(journal)
  const planIds = new Set(planOf(journal).map(step => step.id))
  const givenUpIds = new Set(journal.steps.filter(step => step.origin === 'plan' && !planIds.has(step.id)).map(step => step.id))
  const steps = stepsOf(journal).filter(step => !givenUpIds.has(step.id))
  const spans = steps.some(step => moved.has(step.id)) ? namedSpans(journal, steps) : evenSpans(steps, planIds)
  const oldIds = new Set(journal.steps.filter(step => step.isFromLastAsk).map(step => step.id))
  const isOwn = (step: StepView): boolean => oldIds.size === 0 || planIds.has(step.id)
  const inOrder = spans.flatMap(span => span.steps).filter(step => isOwn(step) && (step.status === 'in_progress' || !oldIds.has(step.id)))
  const current = inOrder.at(currentIn(inOrder))
  const labels = spans.reduce<string[]>((taken, span, index) => [...taken, (taken.includes(span.label) ? '' : span.label) || namedFrom(span.steps, planIds, taken) || partName(index, spans.length)], [])
  return spans.map((span, index) => ({
    id: String(index),
    label: labels[index] ?? '',
    mark: isWorking && span.steps.some(step => step === current) ? 'now' : span.steps.filter(isOwn).every(step => step.status === 'completed') ? 'done' : 'planned',
    steps: span.steps,
  }))
}

function actAfter(act: number, action: Action): number {
  if (action.kind === 'change') return MAKE
  if (action.kind !== 'run' || act === CHECK || LOOKS.test(action.label)) return act
  if (SENDS.test(action.label) || !CHECKS.test(action.label)) return MAKE
  return act === UNDERSTAND ? act : CHECK
}

export function isEachWordNew(names: readonly string[]): boolean {
  const words = names.flatMap(name => [...new Set(specificWords(name))])
  return new Set(words).size === words.length
}

function actNames(journal: Journal): readonly string[] {
  const named = journal.moves.filter(move => move.stepIds.length === 0).map(({ label }) => ACTS.find(act => act === label) ?? givenName(label, STEP_WORDS)).filter(Boolean)
  return named.length === MOVES && isEachWordNew(named) ? named : ACTS
}

const isBroken = ({ outcome }: Action): boolean => outcome === 'failed' || outcome === 'stopped'

const isFailed = (act: number, actions: readonly Action[]): boolean => (act === CHECK ? actions.length > 0 && isBroken(actions.at(-1)!) : act === MAKE && actions.every(isBroken))
const allOpen = (steps: readonly StepView[]): StepView[] => steps.map(step => ({ ...step, status: 'pending' }))
const leftOpen = (steps: readonly StepView[]): StepView[] => steps.map((step, index) => (index === steps.length - 1 ? { ...step, status: 'pending' } : step))

function unplannedMoves(journal: Journal, isWorking: boolean): MoveView[] {
  const held: Action[][] = ACTS.map(() => [])
  let now = UNDERSTAND
  const shownIds = new Set(stepsOf(journal).map(step => step.id))
  const isOwn = (action: Action): boolean => action.ask === journal.ask && shownIds.has(action.stepId)
  for (const action of actionsOf(journal).filter(isOwn)) {
    now = actAfter(now, action)
    held[now]?.push(action)
  }
  return actNames(journal).map((label, index) => {
    const steps = stepsOf(journal, held[index]).filter(step => step.actions.length > 0)
    if (index === now && isWorking) return { id: String(index), label, mark: 'now', steps }
    if (index > now || isFailed(index, held[index] ?? [])) return { id: String(index), label, mark: 'planned', steps: allOpen(steps) }
    if (index === now) return { id: String(index), label, mark: 'planned', steps: leftOpen(steps) }
    return { id: String(index), label, mark: steps.length > 0 ? 'done' : 'planned', steps }
  })
}

export const movesOf = (journal: Journal, isWorking: boolean): MoveView[] =>
  isPlanned(journal) ? plannedMoves(journal, isWorking) : unplannedMoves(journal, isWorking)

export const finishedMoves = (journal: Journal): MoveView[] =>
  movesOf(journal, false).flatMap((move, index): MoveView[] => {
    const isLeftOut = move.steps.length === 0 || (!isPlanned(journal) && isFailed(index, move.steps.flatMap(step => step.actions)))
    return isLeftOut ? [] : [{ ...move, mark: 'done' }]
  })

export function stepMarksOf(move: MoveView): Mark[] {
  if (move.steps.length === 0 || move.mark === 'done') return Array.from({ length: Math.max(1, move.steps.length) }, () => move.mark)
  const current = move.steps.indexOf(move.steps.at(currentIn(move.steps)) as StepView)
  return move.steps.map((step, index) => (move.mark === 'now' && index === current ? 'now' : step.status === 'completed' ? 'done' : 'planned'))
}
