import type { Action, Journal, ActionKind, Move, ActionOutcome, RecordStatus, RecordStep } from '../types'
import type { Listed, PlanChange, PlanItem } from './calls.ts'
import { helperCalled, helperEnded, helperNamed, helperStarted, outcomeWith, withEnd, withHelper } from './helpers.ts'
import type { HelperEvent } from './helpers.ts'
import { isFollowUp, isGoAhead, isLong, isNudge } from './plain.ts'
import { IDENTIFIER, redact } from './redact.ts'
import { APP_PLAN, EMPTY_JOURNAL, TODO_LIST, addAction, enter, isFromApp, isInHand, isSetAside, isTask, isUnfinishedPlan, openGrouped, taskStepId, withAction, withStep } from './steps.ts'

export type ShortStep = { stepId: string; short: string }
export type Labels = {
  kind: 'labelled'
  ask: number
  batch: readonly string[]
  learnedStepId: string
  adds: string
  moves: readonly Move[]
  shortSteps: readonly ShortStep[]
  askedInStepId: string
  doing: string
  title: string
  isNewStep: boolean
  learned: string
}

export type JournalEvent =
  | PlanChange
  | HelperEvent
  | Labels
  | { kind: 'prompted'; goal: string; request: string; isCommand: boolean; isUnclear?: boolean }
  | { kind: 'interjected'; goal: string }
  | { kind: 'turnStarted' }
  | { kind: 'turnEnded'; isAnswered: boolean; isStopped: boolean; question: string }
  | { kind: 'actionStarted'; id: string; shape: ActionKind; label: string; place: string; attempt: string }
  | { kind: 'actionEnded'; id: string; shape: ActionKind; outcome: ActionOutcome; helperId: string; isRefused?: boolean; reason?: string }
  | { kind: 'asked'; question: string }
  | { kind: 'answered' }
  | { kind: 'refused' }
  | { kind: 'waited'; on: string }
  | { kind: 'said'; intention: string; learned: string }

const RUNTIME_ID_FIELDS = new Set(['id', 'callId', 'helperId', 'parentId', 'batch'])
const STEP_ID_FIELDS = new Set(['stepId', 'stepIds', 'learnedStepId', 'askedInStepId'])
const STUCK_AT = 2
const STUCK_WINDOW = 40
const WEIGHT: Record<ActionKind, number> = { helper: 0, look: 0, change: 1, run: 2 }

const isStatus = (word: string): word is RecordStatus => word === 'pending' || word === 'in_progress' || word === 'completed'
const statusFrom = (word: string, fallback: RecordStatus): RecordStatus => (isStatus(word) ? word : fallback)

function pairs(old: readonly RecordStep[], items: readonly PlanItem[]): (RecordStep | undefined)[] {
  const unclaimed = new Set(old)
  const claim = (step: RecordStep | undefined): RecordStep | undefined => (step && unclaimed.delete(step) ? step : undefined)
  const byWords = items.map(planItem => claim(old.find(step => planItem.status !== 'deleted' && step.title !== '' && step.title === planItem.title && unclaimed.has(step))))
  return byWords.map((step, index) => step ?? (old.length === items.length ? claim(old[index]) : undefined))
}

function besideHistory(journal: Journal, plan: readonly RecordStep[]): RecordStep[] {
  const planIds = new Set(plan.map(step => step.id))
  const isWorkedOn = (step: RecordStep): boolean => journal.actions.some(action => action.stepId === step.id)
  const followers = new Map<string, RecordStep[]>()
  let anchor = ''
  for (const step of journal.steps) {
    if (planIds.has(step.id)) anchor = step.id
    else if (step.origin !== 'plan' || isWorkedOn(step)) {
      const kept: RecordStep = step.origin === 'plan' ? { ...step, origin: 'past', status: 'completed', aside: '' } : step
      followers.set(anchor, [...(followers.get(anchor) ?? []), kept])
    }
  }
  return [...(followers.get('') ?? []), ...plan.flatMap(step => [step, ...(followers.get(step.id) ?? [])])]
}

function withLiveNames(before: Journal, after: Journal): Journal {
  const earlier = new Map(before.steps.map(step => [step.id, step]))
  const isSame = ({ id, title, origin }: RecordStep): boolean => earlier.get(id)?.title === title && earlier.get(id)?.origin === origin
  const sameIds = new Set(after.steps.filter(isSame).map(step => step.id))
  return after.moves.every(move => move.stepIds.every(id => sameIds.has(id))) ? after : { ...after, moves: [] }
}

const tasksOf = (journal: Journal): RecordStep[] => journal.steps.filter(step => step.origin === 'plan' && isTask(step))
const listOf = (journal: Journal): RecordStep[] => journal.steps.filter(step => step.origin === 'plan' && !isTask(step))

function enterUnderWay(journal: Journal, among: readonly RecordStep[]): Journal {
  const underWay = among.filter(step => step.status === 'in_progress')
  const active = underWay.find(step => step.id === journal.currentStepId) ?? underWay[0]
  return active ? enter(journal, active.id) : journal
}

const pickedUp = (journal: Journal, isMeant: (step: RecordStep) => boolean): Journal => ({
  ...journal,
  steps: journal.steps.map(step => (isSetAside(step) && isMeant(step) ? { ...step, aside: '' } : step)),
})

const isLeftInHand = (journal: Journal, step: RecordStep): boolean => isInHand(journal, step) || (step.status === 'paused' && step.isInterrupted === true)

const setAside = (journal: Journal): RecordStep[] =>
  journal.steps.map(step => (isUnfinishedPlan(step) && !isSetAside(step) ? { ...step, status: isLeftInHand(journal, step) ? 'paused' : 'pending', aside: 'now' } : step))

function planStep(id: string, { title, status }: PlanItem, before: RecordStep | undefined): RecordStep {
  const isSame = before?.title === title
  return {
    id,
    title: status === 'deleted' ? '' : title,
    short: isSame ? before.short : '',
    status: statusFrom(status, 'pending'),
    origin: 'plan',
    learned: before?.learned ?? '',
    ...(isSame && before.isFromBefore ? { isFromBefore: true } : {}),
    ...(isSame && before.isFromLastAsk !== undefined ? { isFromLastAsk: before.isFromLastAsk } : {}),
  }
}

function planned(journal: Journal, { items, isTodoList }: Extract<PlanChange, { kind: 'planned' }>): Journal {
  const paired = pairs(listOf(journal).filter(step => isFromApp(step) !== isTodoList), items)
  const plan = items.map((planItem, index) => planStep(paired[index]?.id ?? `${isTodoList ? TODO_LIST : APP_PLAN}${journal.serial + index + 1}`, planItem, paired[index]))
  return enterUnderWay(withLiveNames(journal, { ...journal, serial: journal.serial + items.length, steps: besideHistory(journal, [...plan, ...tasksOf(journal)]) }), plan)
}

function stillFromLastAsk(journal: Journal, before: Journal): Journal {
  const oldIds = new Set(before.steps.filter(step => step.isFromLastAsk).map(step => step.id))
  return { ...journal, steps: journal.steps.map(step => (oldIds.has(step.id) ? { ...step, isFromLastAsk: true } : step)) }
}

function tasksFound(journal: Journal, found: readonly Listed[]): Journal {
  const tasks = [...new Map(found.map(task => [task.id, task])).values()].map(task => {
    const id = taskStepId(task.id)
    const before = journal.steps.find(step => step.id === id)
    const step = planStep(id, task, before)
    return before && isSetAside(before) && step.status !== 'completed' ? { ...step, status: before.status, aside: before.aside ?? '' } : step
  })
  const plan = [...listOf(journal), ...tasks]
  const listed = enterUnderWay(withLiveNames(journal, { ...journal, steps: besideHistory(journal, plan) }), plan)
  return stillFromLastAsk(isTask({ id: journal.currentStepId }) ? backToPaused(listed) : listed, journal)
}

function moved(held: Journal, change: Extract<PlanChange, { kind: 'moved' }>): Journal {
  const journal = pickedUp(held, isFromApp)
  const plan = listOf(journal).filter(isFromApp)
  const asideIds = new Set(held.steps.filter(isSetAside).map(step => step.id))
  const isTaskCurrent = isTask({ id: journal.currentStepId })
  const isCurrent = (step: RecordStep): boolean => isInHand(journal, step) || (step.status === 'paused' && (asideIds.has(step.id) || (isTaskCurrent && step.isInterrupted === true)))
  const doneIds = new Set(plan.filter((step, index) => change.done.includes(index + 1) || (change.isAdvance && isCurrent(step))).map(step => step.id))
  const steps = journal.steps.map((step): RecordStep => (doneIds.has(step.id) ? { ...step, status: 'completed' } : step))
  const following = change.isAdvance ? steps.find(step => isUnfinishedPlan(step) && isFromApp(step)) : undefined
  const named = plan[change.start - 1]
  const resumed = isTaskCurrent ? undefined : steps.find(step => step.status === 'paused' && asideIds.has(step.id) && isFromApp(step))
  const nextId = (named?.title ? named : (following ?? resumed))?.id
  return nextId ? enter({ ...journal, steps }, nextId) : { ...journal, steps }
}

function backToPaused(journal: Journal): Journal {
  if (journal.steps.some(step => step.id === journal.currentStepId && step.status === 'in_progress')) return journal
  const paused = journal.steps.findLast(step => step.status === 'paused' && !isSetAside(step) && (isTask(step) || step.isInterrupted === true))
  return paused ? stillFromLastAsk(withStep(enter(journal, paused.id), paused.id, { status: 'paused' }), journal) : journal
}

function taskDeleted(journal: Journal, id: string): Journal {
  const plan = journal.steps.filter(step => step.origin === 'plan' && step.id !== id)
  const left = withLiveNames(journal, { ...journal, steps: besideHistory(journal, plan) })
  return id === journal.currentStepId ? backToPaused(enter(left, '')) : left
}

type TaskChange = { id: string; title: string; status: string; isHelper: boolean }

function taskChanged(held: Journal, change: TaskChange): Journal {
  const id = taskStepId(change.id)
  if (change.status === 'deleted') return taskDeleted(held, id)
  const journal = held.steps.some(step => step.id === id && isSetAside(step)) ? pickedUp(held, change.isHelper ? step => step.id === id : isTask) : held
  const before = journal.steps.find(step => step.id === id && step.origin === 'plan')
  if (!before && !change.title) return journal
  const task: RecordStep = before ?? { id, title: change.title, short: '', status: 'pending', origin: 'plan', learned: '' }
  const listed = before ? journal : { ...journal, steps: [...journal.steps.filter(step => step.id !== id), task] }
  const isRenamed = change.title !== '' && change.title !== task.title
  const wording = isRenamed ? { title: change.title, short: '' } : {}
  const isBesideCurrent = change.isHelper && journal.steps.some(step => step.status === 'in_progress' && step.id !== id)
  if (change.status === 'in_progress' && isBesideCurrent) return withLiveNames(journal, withStep(listed, id, { ...wording, status: 'paused' }))
  if (change.status === 'in_progress') return enter(withLiveNames(journal, withStep(listed, id, wording)), id)
  const updated = withLiveNames(journal, withStep(listed, id, { ...wording, status: statusFrom(change.status, task.status) }))
  return id === journal.currentStepId ? backToPaused(updated) : updated
}

const learn = (journal: Journal, stepId: string, learned: string): Journal =>
  learned ? { ...withStep(journal, stepId, { learned }), learned } : journal

const weightOf = ({ kind, isRefused }: Action): number => (isRefused && kind === 'run' ? WEIGHT.look : WEIGHT[kind])
const isSettled = (action: Action): boolean => action.outcome === 'passed' || action.outcome === 'failed'

function failuresAtEnd(actions: readonly Action[]): number {
  return actions.length - 1 - actions.findLastIndex(action => action.outcome !== 'failed')
}

export function stuckOn(journal: Journal): Action | null {
  const thisTurn = journal.actions.slice(journal.actions.findIndex(action => action.id === journal.actionBefore) + 1)
  const settled = thisTurn.filter(action => action.ask === journal.ask && isSettled(action)).slice(-STUCK_WINDOW)
  const isPast = (failed: Action, at: number): boolean => settled.slice(at + 1).some(later => later.outcome === 'passed' && weightOf(later) >= weightOf(failed))
  const times = ({ attempt }: Action): number => failuresAtEnd(settled.filter(action => action.attempt === attempt))
  return settled.findLast((action, at) => action.outcome === 'failed' && !isPast(action, at) && times(action) >= STUCK_AT) ?? null
}

function actionEnded(journal: Journal, event: Extract<JournalEvent, { kind: 'actionEnded' }>): Journal {
  const action = journal.actions.find(each => each.id === event.id)
  if (!action) return journal
  const isLaunched = event.helperId !== '' && event.outcome === 'passed'
  return withAction(
    isLaunched ? withHelper(journal, action, event.helperId) : journal,
    each => each.id === event.id,
    each => ({
      ...withEnd(each, event.id, event.outcome),
      kind: event.shape,
      ...(event.isRefused ? { isRefused: true } : {}),
      ...(event.reason ? { reason: event.reason } : {}),
    }),
  )
}

const heldBack = (steps: readonly RecordStep[]): RecordStep[] => steps.map(step => (step.origin === 'plan' ? { ...step, isFromLastAsk: true } : step))

function prompted(journal: Journal, event: Extract<JournalEvent, { kind: 'prompted' }>): Journal {
  const isMidPlan = journal.steps.some(isUnfinishedPlan)
  const isSameWork = isFollowUp(event.goal) || (isMidPlan && !isLong(event.request) && !isLong(event.goal))
  if (!event.goal || (journal.goal && !event.isCommand && isSameWork)) {
    const steps = isGoAhead(event.goal) && isMidPlan ? journal.steps : heldBack(journal.steps)
    const isNextTurn = !isMidPlan && journal.ending !== 'none' && !isNudge(event.goal)
    return { ...journal, ask: journal.ask + Number(isNextTurn), asked: event.isUnclear || isFollowUp(event.goal) ? '' : event.goal, question: '', steps }
  }
  const steps = journal.steps.filter(step => step.origin === 'plan' || (isMidPlan && step.origin === 'past'))
  const carried = steps.map((step): RecordStep => (isMidPlan ? { ...step, isFromLastAsk: true } : { ...step, isFromBefore: true }))
  const keptIds = new Set(isMidPlan ? steps.map(step => step.id) : [])
  return {
    ...EMPTY_JOURNAL,
    ask: journal.ask + 1,
    serial: journal.serial,
    request: event.request,
    goal: event.goal,
    ...(event.isUnclear ? { isGoalUnclear: true } : {}),
    asked: event.isUnclear ? '' : event.goal,
    steps: carried,
    actions: journal.actions.filter(action => keptIds.has(action.stepId) || action.outcome === 'running'),
    currentStepId: keptIds.has(journal.currentStepId) ? journal.currentStepId : '',
  }
}

function turnStarted(journal: Journal): Journal {
  const current = journal.steps.find(step => step.id === journal.currentStepId)
  const isMidPlan = current?.origin === 'plan' && !isSetAside(current) && (current.status === 'in_progress' || current.status === 'paused')
  const steps = journal.steps.map((step): RecordStep => (isSetAside(step) ? { ...step, aside: 'before' } : step))
  return { ...journal, steps, currentStepId: isMidPlan ? journal.currentStepId : '', now: EMPTY_JOURNAL.now, doing: isMidPlan ? journal.doing : '', ending: 'none', question: '', waitingFor: '', actionBefore: journal.actions.at(-1)?.id ?? '' }
}

function turnEnded(journal: Journal, event: Extract<JournalEvent, { kind: 'turnEnded' }>): Journal {
  const settled = withAction(
    journal,
    action => action.outcome === 'running',
    action => ({ ...action, outcome: outcomeWith(action, 'stopped') }),
  )
  const ended = settled.steps.map((step): RecordStep => (step.origin === 'grouped' && step.status === 'in_progress' ? { ...step, status: 'completed' } : step))
  const steps = event.isStopped ? setAside({ ...settled, steps: ended }) : ended
  return { ...settled, steps, asked: '', ending: event.isAnswered ? 'finished' : 'interrupted', question: event.question, waitingFor: '' }
}

function said(journal: Journal, event: Extract<JournalEvent, { kind: 'said' }>): Journal {
  const learned = learn(journal, journal.currentStepId, event.learned)
  return event.intention ? { ...learned, now: { sentence: event.intention, age: 0 } } : learned
}

function withShortWords(journal: Journal, event: Labels): Journal {
  const shortById = new Map(event.shortSteps.map(each => [each.stepId, each.short]))
  const isStillThere = event.askedInStepId === journal.currentStepId && journal.ending === 'none'
  return {
    ...journal,
    adds: event.adds || journal.adds,
    moves: event.moves.length ? event.moves : journal.moves,
    doing: (isStillThere && event.doing) || journal.doing,
    steps: journal.steps.map(step => ({ ...step, short: shortById.get(step.id) || step.short })),
  }
}

function labelled(journal: Journal, event: Labels): Journal {
  if (event.ask !== journal.ask) return journal
  const worded = withShortWords(journal, event)
  const lastStepId = worded.actions.findLast(action => event.batch.includes(action.id))?.stepId
  const step = worded.steps.find(each => each.id === lastStepId)
  const learnedStepId = event.learnedStepId || (step?.id ?? '')
  if (!step || step.origin !== 'grouped' || !event.title) return learn(worded, learnedStepId, event.learned)
  if (step.title === '') return learn(withStep(worded, step.id, { title: event.title }), learnedStepId, event.learned)
  if (!event.isNewStep || step.id !== worded.currentStepId) return learn(worded, learnedStepId, event.learned)
  const opened = openGrouped(worded, event.title)
  const regrouped = withAction(
    opened,
    action => action.stepId === step.id && event.batch.includes(action.id),
    action => ({ ...action, stepId: opened.currentStepId }),
  )
  return learn({ ...regrouped, now: worded.now }, opened.currentStepId, event.learned)
}

const stepIdHidden = (id: string): string => (IDENTIFIER.test(id.replace(/^task:/, '')) ? id : redact(id))

function hiddenIn(held: unknown, field = ''): unknown {
  if (RUNTIME_ID_FIELDS.has(field)) return held
  if (typeof held === 'string') return held === '' ? held : STEP_ID_FIELDS.has(field) ? stepIdHidden(held) : redact(held)
  if (Array.isArray(held)) {
    let copy: unknown[] | undefined
    for (let i = 0; i < held.length; i += 1) {
      const next = hiddenIn(held[i], field)
      if (next !== held[i]) {
        copy ??= held.slice()
        copy[i] = next
      }
    }
    return copy ?? held
  }
  if (typeof held !== 'object' || held === null) return held
  const source = held as Record<string, unknown>
  let copy: Record<string, unknown> | undefined
  for (const name of Object.keys(source)) {
    const next = hiddenIn(source[name], name)
    if (next !== source[name]) {
      copy ??= { ...source }
      copy[name] = next
    }
  }
  return copy ?? held
}

function withWordsHidden(event: JournalEvent): JournalEvent {
  const safe = hiddenIn(event) as JournalEvent
  if (safe.kind === 'tasksFound') return { ...safe, tasks: safe.tasks.map(task => ({ ...task, id: stepIdHidden(task.id) })) }
  return safe.kind === 'taskAdded' || safe.kind === 'taskChanged' ? { ...safe, id: stepIdHidden(safe.id) } : safe
}

function applied(journal: Journal, handed: JournalEvent): Journal {
  const event = withWordsHidden(handed)
  switch (event.kind) {
    case 'planned':
      return planned(journal, event)
    case 'moved':
      return moved(journal, event)
    case 'taskAdded':
      return taskChanged(journal, { ...event, status: '', isHelper: false })
    case 'tasksFound':
      return tasksFound(journal, event.tasks)
    case 'taskChanged':
      return taskChanged(journal, event)
    case 'prompted':
      return prompted(journal, event)
    case 'interjected':
      return isGoAhead(event.goal) ? journal : { ...journal, asked: '', doing: '', isGoalUnclear: true, steps: heldBack(journal.steps) }
    case 'turnStarted':
      return turnStarted(journal)
    case 'turnEnded':
      return turnEnded(journal, event)
    case 'actionStarted':
      return addAction(journal, { id: event.id, kind: event.shape, label: event.label, place: event.place, attempt: event.attempt, helpers: [] })
    case 'actionEnded':
      return actionEnded(journal, event)
    case 'helperStarted':
      return helperStarted(journal, event)
    case 'helperNamed':
      return helperNamed(journal, event)
    case 'helperCalled':
      return helperCalled(journal, event)
    case 'helperEnded':
      return helperEnded(journal, event)
    case 'asked':
      return { ...journal, question: event.question }
    case 'answered':
    case 'refused':
      return { ...journal, question: event.kind === 'refused' ? journal.question : '', doing: '', steps: heldBack(journal.steps) }
    case 'waited':
      return { ...journal, waitingFor: event.on }
    case 'said':
      return said(journal, event)
    case 'labelled':
      return labelled(journal, event)
  }
}

const isReopened = (step: RecordStep): boolean => step.isFromBefore === true && step.status !== 'completed'

export function record(journal: Journal, handed: JournalEvent): Journal {
  const next = applied(journal, handed)
  return next.steps.some(isReopened) ? { ...next, steps: next.steps.map(step => (isReopened(step) ? { ...step, isFromBefore: false } : step)) } : next
}
