import type { AgentMapAction, AgentMapJournal, AgentMapKind, AgentMapStatus, AgentMapStep } from '../types'
import { isUnnamed } from './helpers'
import { stuckOn } from './journal'
import { bigPicture, doing, fewWords, openingWords, withReason } from './plain'
import { isUnfinishedPlan } from './steps'

type Tone = 'success' | 'warning' | 'error' | 'suggestion' | 'inactive'
export type Standing = { word: string; tone: Tone; now: string; sentence: string; stuckActionId: string }
export type StepView = {
  id: string
  title: string
  short: string
  status: AgentMapStatus
  learned: string
  actions: readonly AgentMapAction[]
  failures: number
}
export type Mark = 'done' | 'now' | 'planned'
export type PlaceView = { id: string; actions: readonly AgentMapAction[]; isHere: boolean }

export const KINDS: Record<AgentMapKind, { glyph: string; color: string; lane: string }> = {
  look: { glyph: '⌕', color: '#7d8896', lane: 'Looked' },
  change: { glyph: '✎', color: '#b8841a', lane: 'Changed' },
  run: { glyph: '▶', color: '#3987e5', lane: 'Ran' },
  helper: { glyph: '⑂', color: '#cf74c9', lane: 'Helpers' },
}
export const KIND_ORDER = Object.keys(KINDS) as AgentMapKind[]
export const DONE_COLOR = '#2fa57a'
export const FAILED = { glyph: '✕', color: '#d63f3f', past: 'failed' } as const
export const STATUS_GLYPHS: Record<AgentMapStatus, string> = { completed: '✓', in_progress: '●', paused: '◐', pending: '○' }

const PLACEHOLDER_TITLES: Record<AgentMapKind, string> = { look: 'Looking around', change: 'Making changes', run: 'Running commands', helper: 'Helpers at work' }
export const NEEDS_PERSON = 'Needs you'
export const NOW_WORDS = 6
export const ADDS_WORDS = 6
export const STEP_WORDS = 3
const NOW_LASTS_ACTIONS = 8

const callsIn = (action: AgentMapAction): number => Math.max(1, action.helperCalls)
const countOf = (actions: readonly AgentMapAction[], kind: AgentMapKind): number =>
  actions.filter(action => action.kind === kind).reduce((sum, action) => sum + callsIn(action), 0)
const isFailed = (action: AgentMapAction): boolean => action.outcome === 'failed'
export const glyphOf = (action: AgentMapAction): string => (isFailed(action) ? FAILED.glyph : KINDS[action.kind].glyph)

function titleOf(step: AgentMapStep, actions: readonly AgentMapAction[]): string {
  if (step.title) return step.title
  const busiest = KIND_ORDER.reduce((most, kind) => (countOf(actions, kind) > countOf(actions, most) ? kind : most))
  return PLACEHOLDER_TITLES[busiest]
}

function actionsByStep(actions: readonly AgentMapAction[]): Map<string, AgentMapAction[]> {
  const grouped = new Map<string, AgentMapAction[]>()
  for (const action of actions) {
    const held = grouped.get(action.stepId)
    if (held) held.push(action)
    else grouped.set(action.stepId, [action])
  }
  return grouped
}

export function stepsOf(journal: AgentMapJournal): StepView[] {
  const heldByStep = actionsByStep(journal.actions)
  return journal.steps
    .filter(step => step.title || step.origin === 'grouped')
    .map(step => {
      const actions = heldByStep.get(step.id) ?? []
      const title = titleOf(step, actions)
      return { id: step.id, title, short: step.short || fewWords(title, STEP_WORDS), status: step.status, learned: step.learned, actions, failures: actions.filter(isFailed).length }
    })
}

export const actionsOf = (journal: AgentMapJournal): readonly AgentMapAction[] => {
  const stepIds = new Set(journal.steps.map(step => step.id))
  return journal.actions.filter(action => stepIds.has(action.stepId))
}

const isAwaitingHelpers = (journal: AgentMapJournal): boolean =>
  journal.actions.some(action => action.kind === 'helper' && action.outcome === 'running')

const isHeldUp = (journal: AgentMapJournal): boolean => (journal.question !== '' && journal.ending === 'none') || journal.waitingFor !== ''

export const hasContent = (journal: AgentMapJournal, isWorking: boolean): boolean =>
  journal.steps.length > 0 || journal.question !== '' || isHeldUp(journal) || (isWorking && journal.goal !== '')

export const isMapOpen = (journal: AgentMapJournal, isPanelOpen: boolean, isWorking: boolean): boolean =>
  hasContent(journal, isWorking) && (isWorking || isHeldUp(journal) || isAwaitingHelpers(journal) || isPanelOpen)

function latestAction(journal: AgentMapJournal): AgentMapAction | undefined {
  const own = journal.actions.filter(action => action.kind !== 'helper')
  const isRunning = (action: AgentMapAction): boolean => action.outcome === 'running'
  return own.findLast(isRunning) ?? (isHeldUp(journal) ? journal.actions.findLast(isRunning) : undefined) ?? own.at(-1) ?? journal.actions.at(-1)
}

const DOING_BY_KIND: Record<AgentMapKind, string> = {
  look: 'Reading',
  change: 'Changing',
  run: 'Testing',
  helper: 'Helpers on',
}
const SUBJECT_WORDS = 4

export function subjectOf(journal: AgentMapJournal): string {
  const asked = journal.request || journal.goal
  const subject = bigPicture(gainOf(journal) || (doing(asked) ? asked : ''), SUBJECT_WORDS)
  return subject.charAt(0).toLowerCase() + subject.slice(1)
}

const STATUS_SENTENCE = /^(?:i\b|i'm\b|we\b|still\b|waiting\b|done\b|paused\b|stopped\b|working\b|blocked\b|finished\b)/i

export const gainOf = (journal: AgentMapJournal): string => (STATUS_SENTENCE.test(journal.adds) ? '' : journal.adds)

function doingOf(journal: AgentMapJournal): string {
  if (journal.steps.length > 0 && journal.steps.every(step => step.status === 'completed')) return 'Finishing up'
  if (journal.doing) return journal.doing
  const title = journal.steps.find(step => step.id === journal.currentStepId)?.title ?? ''
  const named = title && bigPicture(doing(title) || title, NOW_WORDS)
  if (named) return named
  const action = latestAction(journal)
  const subject = subjectOf(journal)
  return action && subject ? `${DOING_BY_KIND[action.kind]}: ${subject}` : 'Reading your request'
}

function sentenceOf(journal: AgentMapJournal): string {
  if (journal.now.sentence && journal.now.age <= NOW_LASTS_ACTIONS) return journal.now.sentence
  const title = journal.steps.find(step => step.id === journal.currentStepId)?.title ?? ''
  const action = latestAction(journal)
  if (action && (action.stepId === journal.currentStepId || !title)) return withReason(action.doing, title)
  return title ? `Starting on “${title}”.` : 'Reading your request.'
}

type Resting = Omit<Standing, 'stuckActionId'>

function waitedOn(atWork: readonly AgentMapAction[]): string {
  const named = atWork.filter(action => !isUnnamed(action)).map(action => action.label.replace(/^Helpers?:\s*/, ''))
  const rest = atWork.length - named.length
  if (named.length === 0) return rest === 1 ? 'a helper' : `${rest} helpers`
  return [...named, ...(rest ? [`${rest} more`] : [])].join(', ')
}

function restingStanding(journal: AgentMapJournal): Resting {
  const resting = (word: string, tone: Tone, now: string, sentence = now): Resting => ({ word, tone, now, sentence })
  if (journal.ending === 'interrupted') return resting('Stopped', 'warning', 'Ended early', 'It stopped before it finished.')
  const atWork = journal.actions.filter(action => action.kind === 'helper' && action.outcome === 'running')
  const helpers = atWork.reduce((sum, action) => sum + Math.max(1, action.helpers.filter(helper => helper.isRunning).length), 0)
  if (helpers) return resting('Waiting on', 'suggestion', waitedOn(atWork))
  const plan = journal.steps.filter(step => step.origin === 'plan' && step.title)
  const left = plan.filter(isUnfinishedPlan).length
  if (left) return resting('Paused', 'warning', `${left} of ${plan.length} steps left`)
  const added = gainOf(journal) || (plan.length ? `${plan.length} of ${plan.length} steps` : 'Nothing left to do')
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
  return { word: stuck ? 'Stuck' : '', tone: stuck ? 'error' : 'suggestion', now: doingOf(journal), sentence: sentenceOf(journal), stuckActionId: stuck?.id ?? '' }
}

export function placesOf(journal: AgentMapJournal): PlaceView[] {
  const actions = actionsOf(journal)
  const here = actions.at(-1)?.place
  return [...new Set(actions.map(action => action.place))].map(id => ({ id, actions: actions.filter(action => action.place === id), isHere: id === here }))
}
