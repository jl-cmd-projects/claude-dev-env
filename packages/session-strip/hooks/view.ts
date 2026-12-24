import type { Action, ActionKind, Journal, RecordStatus, RecordStep } from '../types'
import { bigPicture, doing, fewWords } from './plain.ts'

export type StepView = {
  id: string
  title: string
  short: string
  status: RecordStatus
  learned: string
  actions: readonly Action[]
  failures: number
}
export type Mark = 'done' | 'now' | 'planned'

export const KINDS: Record<ActionKind, { glyph: string; color: string; lane: string }> = {
  look: { glyph: '⌕', color: '#7d8896', lane: 'Looked' },
  change: { glyph: '✎', color: '#b8841a', lane: 'Changed' },
  run: { glyph: '▶', color: '#3987e5', lane: 'Ran' },
  helper: { glyph: '⑂', color: '#cf74c9', lane: 'Helpers' },
}
const KIND_ORDER = Object.keys(KINDS) as ActionKind[]
export const DONE_COLOR = '#2fa57a'
export const FAILED = { glyph: '✕', color: '#d63f3f', past: 'failed' } as const

const DOING_BY_KIND: Record<ActionKind, string> = { look: 'Reading', change: 'Changing', run: 'Testing', helper: 'Helpers on' }
export const ADDS_WORDS = 6
export const STEP_WORDS = 3
const SUBJECT_WORDS = 4
const STATUS_SENTENCE = /^(?:i\b|i'm\b|we\b|still\b|waiting\b|done\b|paused\b|stopped\b|working\b|blocked\b|finished\b)/i

const callsIn = (action: Action): number => Math.max(1, action.helperCalls)
const countOf = (actions: readonly Action[], kind: ActionKind): number =>
  actions.filter(action => action.kind === kind).reduce((sum, action) => sum + callsIn(action), 0)
const isFailed = (action: Action): boolean => action.outcome === 'failed'
export const glyphOf = (action: Action): string => (isFailed(action) ? FAILED.glyph : KINDS[action.kind].glyph)

export const gainOf = (journal: Journal): string => (STATUS_SENTENCE.test(journal.adds) ? '' : journal.adds)

export function subjectOf(journal: Journal): string {
  const asked = journal.request || journal.goal
  const subject = bigPicture(gainOf(journal) || (doing(asked) ? asked : ''), SUBJECT_WORDS)
  return subject.charAt(0).toLowerCase() + subject.slice(1)
}

function titleOf(step: RecordStep, actions: readonly Action[], subject: string): string {
  if (step.title) return step.title
  const busiest = KIND_ORDER.reduce((most, kind) => (countOf(actions, kind) > countOf(actions, most) ? kind : most))
  return `${DOING_BY_KIND[busiest]}: ${subject || 'your request'}`
}

function actionsByStep(actions: readonly Action[]): Map<string, Action[]> {
  const grouped = new Map<string, Action[]>()
  for (const action of actions) {
    const held = grouped.get(action.stepId)
    if (held) held.push(action)
    else grouped.set(action.stepId, [action])
  }
  return grouped
}

export function stepsOf(journal: Journal): StepView[] {
  const heldByStep = actionsByStep(journal.actions)
  return journal.steps
    .filter(step => step.title || step.origin === 'grouped')
    .map(step => {
      const actions = heldByStep.get(step.id) ?? []
      const title = titleOf(step, actions, subjectOf(journal))
      return { id: step.id, title, short: step.short || fewWords(title, STEP_WORDS), status: step.status, learned: step.learned, actions, failures: actions.filter(isFailed).length }
    })
}

export const actionsOf = (journal: Journal): readonly Action[] => {
  const stepIds = new Set(journal.steps.map(step => step.id))
  return journal.actions.filter(action => stepIds.has(action.stepId))
}

export const hasRoute = (journal: Journal, isWorking: boolean): boolean => journal.steps.length > 0 || (isWorking && journal.goal !== '')
