import type { AgentMapAction, AgentMapJournal, AgentMapKind, AgentMapMove, AgentMapOutcome, AgentMapStatus, AgentMapStep } from '../types'
import type { PlanChange, PlanItem } from './calls'
import { helperCalled, helperEnded, helperStarted } from './helpers'
import type { HelperEvent } from './helpers'
import { isFollowUp } from './plain'
import { EMPTY_JOURNAL, addAction, enter, isUnfinishedPlan, openGrouped, withAction, withStep } from './steps'
import { clip } from './text'

export type ShortStep = { stepId: string; short: string }
export type Labels = {
  kind: 'labelled'
  ask: number
  batch: readonly string[]
  learnedStepId: string
  adds: string
  moves: readonly AgentMapMove[]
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
  | { kind: 'prompted'; goal: string; request: string; isCommand: boolean }
  | { kind: 'turnStarted' }
  | { kind: 'turnEnded'; isAnswered: boolean; answer: string; question: string }
  | { kind: 'actionStarted'; id: string; shape: AgentMapKind; label: string; doing: string; place: string; detail: string }
  | { kind: 'actionEnded'; id: string; shape: AgentMapKind; report: string; reason: string; outcome: AgentMapOutcome; helperId: string }
  | { kind: 'asked'; question: string }
  | { kind: 'answered' }
  | { kind: 'waited'; on: string }
  | { kind: 'said'; intention: string; learned: string }

const STUCK_AT = 2
export const LEARNED_LIMIT = 140
const STUCK_WINDOW = 40

const isStatus = (word: string): word is AgentMapStatus => word === 'pending' || word === 'in_progress' || word === 'completed'
const statusFrom = (word: string, fallback: AgentMapStatus): AgentMapStatus => (isStatus(word) ? word : fallback)

function pairs(old: readonly AgentMapStep[], items: readonly PlanItem[]): (AgentMapStep | undefined)[] {
  const unclaimed = new Set(old)
  const claim = (step: AgentMapStep | undefined): AgentMapStep | undefined => (step && unclaimed.delete(step) ? step : undefined)
  const byWords = items.map(item => claim(old.find(step => step.title === item.title && unclaimed.has(step))))
  return byWords.map((step, index) => step ?? (old.length === items.length ? claim(old[index]) : undefined))
}

function besideHistory(journal: AgentMapJournal, plan: readonly AgentMapStep[]): AgentMapStep[] {
  const planIds = new Set(plan.map(step => step.id))
  const isWorkedOn = (step: AgentMapStep): boolean => journal.actions.some(action => action.stepId === step.id)
  const followers = new Map<string, AgentMapStep[]>()
  let anchor = ''
  for (const step of journal.steps) {
    if (planIds.has(step.id)) anchor = step.id
    else if (step.origin !== 'plan' || isWorkedOn(step)) {
      const kept: AgentMapStep = step.origin === 'plan' ? { ...step, origin: 'past', status: 'completed' } : step
      followers.set(anchor, [...(followers.get(anchor) ?? []), kept])
    }
  }
  return [...(followers.get('') ?? []), ...plan.flatMap(step => [step, ...(followers.get(step.id) ?? [])])]
}

function planned(journal: AgentMapJournal, items: readonly PlanItem[]): AgentMapJournal {
  const paired = pairs(journal.steps.filter(step => step.origin === 'plan'), items)
  const plan = items.map((item, index): AgentMapStep => {
    const before = paired[index]
    const isSame = before?.title === item.title
    return {
      id: before?.id ?? `plan:${journal.serial + index + 1}`,
      title: item.status === 'deleted' ? '' : item.title,
      short: isSame ? before.short : '',
      status: statusFrom(item.status, 'pending'),
      origin: 'plan',
      learned: before?.learned ?? '',
    }
  })
  const listed = { ...journal, serial: journal.serial + items.length, steps: besideHistory(journal, plan) }
  const underWay = plan.filter(step => step.status === 'in_progress')
  const active = underWay.find(step => step.id === journal.currentStepId) ?? underWay[0]
  return active ? enter(listed, active.id) : listed
}

function moved(journal: AgentMapJournal, change: Extract<PlanChange, { kind: 'moved' }>): AgentMapJournal {
  const plan = journal.steps.filter(step => step.origin === 'plan')
  const doneIds = new Set(plan.filter((step, index) => change.done.includes(index + 1) || (change.isAdvance && step.status === 'in_progress')).map(step => step.id))
  const steps = journal.steps.map((step): AgentMapStep => (doneIds.has(step.id) ? { ...step, status: 'completed' } : step))
  const following = change.isAdvance ? steps.find(isUnfinishedPlan) : undefined
  const nextId = (plan[change.start - 1] ?? following)?.id
  return nextId ? enter({ ...journal, steps }, nextId) : { ...journal, steps }
}

function resumePaused(journal: AgentMapJournal): AgentMapJournal {
  if (journal.steps.some(step => step.id === journal.currentStepId && step.status === 'in_progress')) return journal
  const paused = journal.steps.findLast(step => step.status === 'paused')
  return paused ? enter(journal, paused.id) : journal
}

type TaskChange = { id: string; title: string; status: string }

function taskChanged(journal: AgentMapJournal, change: TaskChange): AgentMapJournal {
  const id = `task:${change.id}`
  const before = journal.steps.find(step => step.id === id)
  if (change.status === 'deleted') return { ...journal, steps: journal.steps.filter(step => step.id !== id) }
  if (!before && !change.title) return journal
  const task: AgentMapStep = before ?? { id, title: change.title, short: '', status: 'pending', origin: 'plan', learned: '' }
  const listed = before ? journal : { ...journal, steps: [...journal.steps, task] }
  const isRenamed = change.title !== '' && change.title !== task.title
  const wording = isRenamed ? { title: change.title, short: '' } : {}
  if (change.status === 'in_progress') return enter(withStep(listed, id, wording), id)
  const updated = withStep(listed, id, { ...wording, status: statusFrom(change.status, task.status) })
  return id === journal.currentStepId ? resumePaused(updated) : updated
}

const learn = (journal: AgentMapJournal, stepId: string, learned: string): AgentMapJournal =>
  learned ? { ...withStep(journal, stepId, { learned }), learned } : journal

const isSettled = (action: AgentMapAction): boolean => action.outcome === 'passed' || action.outcome === 'failed'

function failuresAtEnd(actions: readonly AgentMapAction[]): number {
  return actions.length - 1 - actions.findLastIndex(action => action.outcome !== 'failed')
}

export function stuckOn(journal: AgentMapJournal): { action: AgentMapAction; times: number } | null {
  const settled = journal.actions.filter(action => action.ask === journal.ask && isSettled(action)).slice(-STUCK_WINDOW)
  const last = settled.findLast(action => action.outcome === 'failed' || action.kind === 'run')
  if (last?.outcome !== 'failed') return null
  const sameAttempt = settled.filter(action => action.detail === last.detail && action.kind === last.kind)
  const times = Math.max(failuresAtEnd(sameAttempt), failuresAtEnd(settled))
  return times >= STUCK_AT ? { action: last, times } : null
}

function actionEnded(journal: AgentMapJournal, event: Extract<JournalEvent, { kind: 'actionEnded' }>): AgentMapJournal {
  const action = journal.actions.find(each => each.id === event.id)
  if (!action) return journal
  const isLaunched = event.helperId !== '' && event.outcome === 'passed'
  const isNew = isLaunched && !action.helpers.some(helper => helper.id === event.helperId)
  const helpers = isNew ? [...action.helpers, { id: event.helperId, isRunning: true }] : action.helpers
  const isLeftRunning = isLaunched && helpers.some(helper => helper.isRunning)
  const settled = withAction(
    journal,
    each => each === action,
    each => ({ ...each, kind: event.shape, helpers, report: isLaunched && each.report ? each.report : event.report, outcome: isLeftRunning ? 'running' : event.outcome }),
  )
  const isRepeated = event.outcome === 'failed' && event.reason !== '' && stuckOn(settled)?.action.id === action.id
  return isRepeated ? learn(settled, settled.currentStepId, clip(`${action.label}: ${event.reason}`, LEARNED_LIMIT)) : settled
}

function prompted(journal: AgentMapJournal, event: Extract<JournalEvent, { kind: 'prompted' }>): AgentMapJournal {
  if (!event.goal || (journal.goal && !event.isCommand && isFollowUp(event.goal))) return { ...journal, question: '', answer: '' }
  const steps = journal.steps.some(isUnfinishedPlan) ? journal.steps.filter(step => step.origin !== 'grouped') : []
  const keptIds = new Set(steps.map(step => step.id))
  return {
    ...EMPTY_JOURNAL,
    ask: journal.ask + 1,
    serial: journal.serial,
    request: event.request,
    goal: event.goal,
    steps,
    actions: journal.actions.filter(action => keptIds.has(action.stepId) || action.outcome === 'running'),
    currentStepId: keptIds.has(journal.currentStepId) ? journal.currentStepId : '',
  }
}

function turnStarted(journal: AgentMapJournal): AgentMapJournal {
  const current = journal.steps.find(step => step.id === journal.currentStepId)
  const isMidPlan = current?.origin === 'plan' && current.status === 'in_progress'
  return { ...journal, currentStepId: isMidPlan ? journal.currentStepId : '', now: EMPTY_JOURNAL.now, doing: isMidPlan ? journal.doing : '', ending: 'none', question: '', waitingFor: '', answer: '' }
}

function turnEnded(journal: AgentMapJournal, event: Extract<JournalEvent, { kind: 'turnEnded' }>): AgentMapJournal {
  const settled = withAction(
    journal,
    action => action.outcome === 'running' && action.kind !== 'helper',
    action => ({ ...action, outcome: 'stopped' }),
  )
  const steps = settled.steps.map((step): AgentMapStep => (step.origin === 'grouped' && step.status === 'in_progress' ? { ...step, status: 'completed' } : step))
  return { ...settled, steps, ending: event.isAnswered ? 'finished' : 'interrupted', question: event.question, answer: event.answer, waitingFor: '' }
}

function said(journal: AgentMapJournal, event: Extract<JournalEvent, { kind: 'said' }>): AgentMapJournal {
  const learned = learn(journal, journal.currentStepId, event.learned)
  return event.intention ? { ...learned, now: { sentence: event.intention, age: 0 } } : learned
}

function withShortWords(journal: AgentMapJournal, event: Labels): AgentMapJournal {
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

function labelled(journal: AgentMapJournal, event: Labels): AgentMapJournal {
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

export function record(journal: AgentMapJournal, event: JournalEvent): AgentMapJournal {
  switch (event.kind) {
    case 'planned':
      return planned(journal, event.items)
    case 'moved':
      return moved(journal, event)
    case 'taskAdded':
      return taskChanged(journal, { ...event, status: '' })
    case 'taskChanged':
      return taskChanged(journal, event)
    case 'prompted':
      return prompted(journal, event)
    case 'turnStarted':
      return turnStarted(journal)
    case 'turnEnded':
      return turnEnded(journal, event)
    case 'actionStarted':
      return addAction(journal, { id: event.id, kind: event.shape, label: event.label, doing: event.doing, place: event.place, detail: event.detail, helpers: [] })
    case 'actionEnded':
      return actionEnded(journal, event)
    case 'helperStarted':
      return helperStarted(journal, event)
    case 'helperCalled':
      return helperCalled(journal, event)
    case 'helperEnded':
      return helperEnded(journal, event)
    case 'asked':
      return { ...journal, question: event.question }
    case 'answered':
      return { ...journal, question: '' }
    case 'waited':
      return { ...journal, waitingFor: event.on }
    case 'said':
      return said(journal, event)
    case 'labelled':
      return labelled(journal, event)
  }
}
