import type { AgentMapAction, AgentMapJournal, AgentMapKind, AgentMapScore, AgentMapStatus, AgentMapStep } from '../types'
import { stuckOn } from './journal'
import { bigPicture, doing, fewWords, openingWords, withReason } from './plain'
import { isUnfinishedPlan } from './steps'

type Tone = 'success' | 'warning' | 'error' | 'suggestion' | 'inactive'
export type Standing = { word: string; tone: Tone; now: string; sentence: string; stuckActionId: string }
type Tally = { kind: AgentMapKind | 'failed'; count: number; words: string }
export type StepView = {
  id: string
  number: number
  title: string
  short: string
  status: AgentMapStatus
  learned: string
  actions: readonly AgentMapAction[]
  failures: number
}
export type Mark = 'done' | 'now' | 'planned'
export type PlaceView = { id: string; actions: readonly AgentMapAction[]; isHere: boolean }
export type ScoreView = { id: AgentMapScore; count: number; words: string }

export const KINDS: Record<AgentMapKind, { glyph: string; color: string; past: string; lane: string }> = {
  look: { glyph: '⌕', color: '#7d8896', past: 'looked', lane: 'Looked' },
  change: { glyph: '✎', color: '#b8841a', past: 'changed', lane: 'Changed' },
  run: { glyph: '▶', color: '#3987e5', past: 'ran', lane: 'Ran' },
  helper: { glyph: '⑂', color: '#cf74c9', past: 'by helpers', lane: 'Helpers' },
}
export const KIND_ORDER = Object.keys(KINDS) as AgentMapKind[]
export const DONE_COLOR = '#2fa57a'
export const FAILED = { glyph: '✕', color: '#d63f3f', past: 'failed' } as const
export const STATUS_MARKS: Record<AgentMapStatus, { glyph: string; words: string }> = {
  completed: { glyph: '✓', words: 'done' },
  in_progress: { glyph: '●', words: 'under way' },
  paused: { glyph: '◐', words: 'started, waiting' },
  pending: { glyph: '○', words: 'not started' },
}

const PLACEHOLDER_TITLES: Record<AgentMapKind, string> = { look: 'Looking around', change: 'Making changes', run: 'Running commands', helper: 'Helpers at work' }
export const NEEDS_PERSON = 'Needs you'
export const NOW_WORDS = 6
export const ADDS_WORDS = 6
export const STEP_WORDS = 3
const NOW_LASTS_ACTIONS = 8
const PERCENT = 100

const callsIn = (action: AgentMapAction): number => Math.max(1, action.helperCalls)
const countOf = (actions: readonly AgentMapAction[], kind: AgentMapKind): number =>
  actions.filter(action => action.kind === kind).reduce((sum, action) => sum + callsIn(action), 0)
const isFailed = (action: AgentMapAction): boolean => action.outcome === 'failed'

export function tallies(actions: readonly AgentMapAction[]): Tally[] {
  const failures = actions.filter(isFailed).length
  const counted: Tally[] = KIND_ORDER.map(kind => ({ kind, count: countOf(actions, kind), words: KINDS[kind].past })).filter(tally => tally.count > 0)
  return failures ? [...counted, { kind: 'failed', count: failures, words: FAILED.past }] : counted
}

function titleOf(step: AgentMapStep, actions: readonly AgentMapAction[]): string {
  if (step.title) return step.title
  const busiest = KIND_ORDER.reduce((most, kind) => (countOf(actions, kind) > countOf(actions, most) ? kind : most))
  return PLACEHOLDER_TITLES[busiest]
}

export function stepsOf(journal: AgentMapJournal): StepView[] {
  return journal.steps
    .filter(step => step.title || step.origin === 'grouped')
    .map((step, index) => {
      const actions = journal.actions.filter(action => action.stepId === step.id)
      const title = titleOf(step, actions)
      return { id: step.id, number: index + 1, title, short: step.short || fewWords(title, STEP_WORDS), status: step.status, learned: step.learned, actions, failures: actions.filter(isFailed).length }
    })
}

export const actionsOf = (journal: AgentMapJournal): readonly AgentMapAction[] => {
  const stepIds = new Set(journal.steps.map(step => step.id))
  return journal.actions.filter(action => stepIds.has(action.stepId))
}

const isHeldUp = (journal: AgentMapJournal): boolean => (journal.question !== '' && journal.ending === 'none') || journal.waitingFor !== ''

export const hasContent = (journal: AgentMapJournal, isWorking: boolean): boolean =>
  journal.steps.length > 0 || journal.question !== '' || isHeldUp(journal) || (isWorking && journal.goal !== '')

export const isMapOpen = (journal: AgentMapJournal, isPanelOpen: boolean, isWorking: boolean): boolean =>
  hasContent(journal, isWorking) && (isWorking || isHeldUp(journal) || isPanelOpen)

function latestAction(journal: AgentMapJournal): AgentMapAction | undefined {
  const own = journal.actions.filter(action => action.kind !== 'helper')
  const isRunning = (action: AgentMapAction): boolean => action.outcome === 'running'
  return own.findLast(isRunning) ?? (isHeldUp(journal) ? journal.actions.findLast(isRunning) : undefined) ?? own.at(-1) ?? journal.actions.at(-1)
}

const DOING_BY_KIND: Record<AgentMapKind, string> = {
  look: 'Finding out how it works',
  change: 'Making the change',
  run: 'Checking that it works',
  helper: 'Helpers are looking into it',
}

export const gainOf = (journal: AgentMapJournal): { name: string; words: string } =>
  journal.adds ? { name: 'Adds', words: journal.adds } : { name: 'Asked', words: bigPicture(journal.goal, ADDS_WORDS) }

function doingOf(journal: AgentMapJournal): string {
  if (journal.steps.length > 0 && journal.steps.every(step => step.status === 'completed')) return 'Finishing up'
  if (journal.doing) return journal.doing
  const title = journal.steps.find(step => step.id === journal.currentStepId)?.title ?? ''
  const named = title && bigPicture(doing(title) || title, NOW_WORDS)
  if (named) return named
  const action = latestAction(journal)
  return action ? DOING_BY_KIND[action.kind] : 'Reading your request'
}

function sentenceOf(journal: AgentMapJournal): string {
  if (journal.now.sentence && journal.now.age <= NOW_LASTS_ACTIONS) return journal.now.sentence
  const title = journal.steps.find(step => step.id === journal.currentStepId)?.title ?? ''
  const action = latestAction(journal)
  if (action && (action.stepId === journal.currentStepId || !title)) return withReason(action.doing, title)
  return title ? `Starting on “${title}”.` : 'Reading your request.'
}

type Resting = Omit<Standing, 'stuckActionId'>

function restingStanding(journal: AgentMapJournal): Resting {
  const resting = (word: string, tone: Tone, now: string, sentence = now): Resting => ({ word, tone, now, sentence })
  if (journal.ending === 'interrupted') return resting('Stopped', 'warning', 'Ended early', 'It stopped before it finished.')
  const helpers = journal.actions.filter(action => action.kind === 'helper' && action.outcome === 'running').length
  if (helpers) return resting('Waiting', 'suggestion', helpers === 1 ? 'A helper is working' : `${helpers} helpers are working`)
  const plan = journal.steps.filter(step => step.origin === 'plan' && step.title)
  const left = plan.filter(isUnfinishedPlan).length
  if (left) return resting('Paused', 'warning', `${left} of ${plan.length} steps left`)
  const added = journal.adds || (plan.length ? `${plan.length} of ${plan.length} steps` : 'Nothing left to do')
  return resting('Done', 'success', added, journal.answer || added)
}

export function standingOf(journal: AgentMapJournal, isWorking: boolean): Standing {
  if (journal.question) return { word: NEEDS_PERSON, tone: 'warning', now: openingWords(journal.question, NOW_WORDS), sentence: journal.question, stuckActionId: '' }
  if (journal.waitingFor) {
    const label = latestAction(journal)?.label
    return { word: NEEDS_PERSON, tone: 'warning', now: journal.waitingFor, sentence: label ? `${journal.waitingFor}: ${label}` : journal.waitingFor, stuckActionId: '' }
  }
  if (!isWorking) return { ...restingStanding(journal), stuckActionId: '' }
  const stuck = stuckOn(journal)
  if (stuck) return { word: 'Stuck', tone: 'error', now: doingOf(journal), sentence: sentenceOf(journal), stuckActionId: stuck.action.id }
  return { word: '', tone: 'suggestion', now: doingOf(journal), sentence: sentenceOf(journal), stuckActionId: '' }
}

export function placesOf(journal: AgentMapJournal): PlaceView[] {
  const actions = actionsOf(journal)
  const here = actions.at(-1)?.place
  return [...new Set(actions.map(action => action.place))].map(id => ({ id, actions: actions.filter(action => action.place === id), isHere: id === here }))
}

export function scoreActions(journal: AgentMapJournal, score: AgentMapScore): readonly AgentMapAction[] {
  if (score === 'learned' || score === 'asked') return []
  return actionsOf(journal).filter(action => (score === 'failed' ? isFailed(action) : action.kind === score))
}

export function scoresOf(journal: AgentMapJournal): ScoreView[] {
  const count = (score: AgentMapScore): number => scoreActions(journal, score).length
  return [
    { id: 'learned', count: journal.steps.filter(step => step.learned).length, words: 'things learned' },
    { id: 'change', count: count('change'), words: 'changes made' },
    { id: 'run', count: count('run'), words: 'checks and commands' },
    { id: 'failed', count: count('failed'), words: 'failures' },
    { id: 'asked', count: journal.question || journal.waitingFor ? 1 : 0, words: 'waiting on you' },
  ]
}

export function percentDone(journal: AgentMapJournal): number {
  const steps = stepsOf(journal)
  return steps.length ? Math.round((PERCENT * steps.filter(step => step.status === 'completed').length) / steps.length) : 0
}
