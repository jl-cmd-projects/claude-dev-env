import type { Action, Journal } from '../types'
import { specificWords } from './plain.ts'
import { isSetAside } from './steps.ts'
import { STEP_WORDS, actionsOf, givenName, planOf, stepsOf } from './view.ts'
import type { Mark, StepView } from './view.ts'

export type MoveView = { id: string; label: string; mark: Mark; steps: readonly StepView[]; currentId: string; isFailed: boolean; isPlan: boolean }
type Span = { label: string; steps: readonly StepView[] }

export const ACTS = ['Understand the request', 'Make the change', 'Check it works'] as const
const UNDERSTAND = 0
const MAKE = 1
const CHECK = 2
const WHOLE = 'The whole job'
const PARTS = ['First part', 'Next part', 'Last part'] as const
const CHECKS = /\b(?:audit|check|lint|mypy|prove|pytest|screenshot|smoke|spec|suite|test|tsc|typecheck|validate|verify|vitest)(?:s|e?d|ing)?\b/i
const LOOKS = /^(?:analy[sz]e|compare|count|describe|examine|explain|fetch|find|get|identify|inspect|list|look|measure|open|print|query|read|search|see|show|summari[sz]e|view|wait|watch)\b/i
const MAKES = /^(?:add|create|delete|kill|remove|rename|write)\b/i
const SENDS = /^(?:commit|deploy|install|merge|publish|push|send)\b/i
export const MOVES = ACTS.length

export const isPlanned = (journal: Journal): boolean => planOf(journal).length > 0

const movedIds = (journal: Journal): Set<string> => new Set(journal.moves.flatMap(move => move.stepIds))

export function needsMoves(journal: Journal): boolean {
  if (!isPlanned(journal)) return journal.moves.length === 0
  const moved = movedIds(journal)
  return planOf(journal).some(step => !moved.has(step.id))
}

const isCurrent = (step: StepView, currentStepId: string): boolean =>
  step.status === 'in_progress' || (step.status === 'paused' && step.id === currentStepId)

function currentIn(steps: readonly StepView[], currentStepId = ''): number {
  const underWay = steps.findIndex(step => isCurrent(step, currentStepId))
  return underWay === -1 ? steps.findIndex(step => step.status !== 'completed') : underWay
}

function namedFrom(steps: readonly StepView[], kinds: readonly ((step: StepView) => boolean)[], taken: readonly string[]): string {
  const planned = kinds.map(isOfKind => steps.filter(isOfKind)).find(held => held.length > 0) ?? steps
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
  const isCounted = (step: StepView): boolean => oldIds.size === 0 || planIds.has(step.id)
  const isNew = (step: StepView): boolean => planIds.has(step.id) && !oldIds.has(step.id)
  const hasNew = steps.some(isNew)
  const activeId = journal.steps.some(step => step.id === journal.currentStepId && step.status === 'paused' && !isSetAside(step)) ? journal.currentStepId : ''
  const inOrder = spans.flatMap(span => span.steps).filter(step => (hasNew && oldIds.size > 0 ? isNew(step) || step.status === 'in_progress' || step.id === activeId : isCounted(step) && (step.status === 'in_progress' || step.id === activeId || !oldIds.has(step.id))))
  const current = inOrder.at(currentIn(inOrder, activeId))
  const labels = spans.reduce<string[]>((taken, span, index) => [...taken, (taken.includes(span.label) ? '' : span.label) || namedFrom(span.steps, [isNew, step => planIds.has(step.id)], taken) || partName(index, spans.length)], [])
  return spans.map((span, index) => ({
    id: String(index),
    label: labels[index] ?? '',
    mark: isWorking && span.steps.some(step => step === current) ? 'now' : span.steps.filter(isCounted).every(step => step.status === 'completed') ? 'done' : 'planned',
    steps: span.steps,
    currentId: current?.id ?? '',
    isFailed: false,
    isPlan: true,
  }))
}

const isCheck = ({ kind, label }: Action): boolean => kind === 'run' && CHECKS.test(label) && !MAKES.test(label)

function actAfter(act: number, action: Action): number {
  if (action.kind === 'change') return MAKE
  if (action.kind !== 'run' || act === CHECK || LOOKS.test(action.label)) return act
  if (SENDS.test(action.label) || !isCheck(action)) return MAKE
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

function hasFailedCheck(actions: readonly Action[]): boolean {
  const changedAt = actions.findLastIndex(action => action.kind === 'change' && !isBroken(action))
  const isFresh = actions.slice(changedAt + 1).some(isCheck)
  const last = new Map(actions.slice(isFresh ? changedAt + 1 : 0).filter(isCheck).map(action => [action.label, action]))
  return [...last.values()].some(isBroken)
}

const hasFailedChange = (actions: readonly Action[]): boolean => actions.filter(action => actAfter(UNDERSTAND, action) === MAKE).every(isBroken)

const allOpen = (steps: readonly StepView[]): StepView[] => steps.map(step => ({ ...step, status: 'pending' }))
const leftOpen = (steps: readonly StepView[]): StepView[] => steps.map((step, index) => (index === steps.length - 1 ? { ...step, status: 'pending' } : step))

function unplannedMoves(journal: Journal, isWorking: boolean): MoveView[] {
  const held: Action[][] = ACTS.map(() => [])
  let now = UNDERSTAND
  const shownIds = new Set(stepsOf(journal).map(step => step.id))
  const isOwn = (action: Action): boolean => action.ask === journal.ask && shownIds.has(action.stepId)
  const own = actionsOf(journal).filter(isOwn)
  for (const action of own) {
    now = actAfter(now, action)
    held[now]?.push(action)
  }
  const failed = [false, hasFailedChange(held[MAKE] ?? []), hasFailedCheck(own)]
  return actNames(journal).map((label, index) => {
    const isFailed = failed[index] ?? false
    const steps = stepsOf(journal, held[index]).filter(step => step.actions.length > 0)
    const move = { id: String(index), label, steps, currentId: steps.at(currentIn(steps, journal.currentStepId))?.id ?? '', isFailed, isPlan: false }
    if (index === now && isWorking) return { ...move, mark: 'now' }
    if (index > now || isFailed) return { ...move, mark: 'planned', steps: allOpen(steps) }
    if (index === now) return { ...move, mark: 'planned', steps: leftOpen(steps) }
    return { ...move, mark: steps.length > 0 ? 'done' : 'planned' }
  })
}

export const movesOf = (journal: Journal, isWorking: boolean): MoveView[] =>
  isPlanned(journal) ? plannedMoves(journal, isWorking) : unplannedMoves(journal, isWorking)

export const finishedMoves = (journal: Journal): MoveView[] =>
  movesOf(journal, false).flatMap((move): MoveView[] => (move.steps.length === 0 || move.isFailed ? [] : [{ ...move, mark: 'done' }]))

export function stepMarksOf(move: MoveView): Mark[] {
  if (move.steps.length === 0 || move.mark === 'done') return Array.from({ length: Math.max(1, move.steps.length) }, () => move.mark)
  return move.steps.map(step => (move.mark === 'now' && step.id === move.currentId ? 'now' : step.status === 'completed' ? 'done' : 'planned'))
}
