import type { Action, ActionKind, Journal, RecordStatus, RecordStep } from '../types'
import { PLACE_IN_PLAN, bigPicture, doing, instruction, isNamedThing, isNews, isStatement, isUnderWay, losesMeaning, plainOrBigPicture, shortRequest } from './plain.ts'
import { isInHand, isLeftOver, isSetAside } from './steps.ts'
import { CURLY_APOSTROPHE, unspoken } from './text.ts'

export type StepView = { id: string; title: string; status: RecordStatus; learned: string; actions: readonly Action[] }
export type Mark = 'done' | 'now' | 'planned'

export const NOW_WORDS = 6
export const ADDS_WORDS = 6
export const STEP_WORDS = 3
const GOAL_WORDS = 8
const LINE_WORDS = 60
const CUT = '…'

const WORK_BY_KIND: Record<ActionKind, string> = { look: 'Reading', change: 'Making changes', run: 'Running checks', helper: 'Helpers at work' }
const KINDS = Object.keys(WORK_BY_KIND) as ActionKind[]
const GLYPH_BY_KIND: Record<ActionKind, string> = { look: '⌕', change: '✎', run: '▷', helper: '⑂' }
const FAILED_GLYPH = '✕'
const FILE_LABEL = /^(?:Read|Edit|Write) \S+$/
const STATUS_WORD = /^(?:\d|(?:none|nothing|no|yes|thanks|thank you|let me|let's see|ok(?:ay)?|sounds good|ready|i'm|i've|we're|it's|that's|all|(?!(?:check|confirm|ensure|make|see|test|verify) )\w+(?: \w+)? (?:pass|fail|work)|still|waiting|done|paused|stopped|working|blocked|finished)\b)/i
const FINISHING = 'Finishing up'
export const WORKING = 'Working on your request'

function workIn(actions: readonly Action[]): string {
  const counts: Record<ActionKind, number> = { look: 0, change: 0, run: 0, helper: 0 }
  for (const action of actions) counts[action.kind] += 1
  return WORK_BY_KIND[KINDS.reduce((most, kind) => (counts[kind] > counts[most] ? kind : most))]
}

const plainWording = plainOrBigPicture

export const actionWords = (action: Action): string => (FILE_LABEL.test(action.label) ? '' : plainWording(action.label)) || workIn([action])

export function partWords(label: string, actions: readonly Action[]): string {
  const [first] = actions
  if (first && actions.every(action => action.label === first.label)) return actionWords(first)
  return plainWording(label) || workIn(actions)
}

export const glyphOf = (action: Action): string => (action.outcome === 'failed' ? FAILED_GLYPH : GLYPH_BY_KIND[action.kind])

export const actionsOf = (journal: Journal): readonly Action[] => {
  const stepIds = new Set(journal.steps.map(step => step.id))
  return journal.actions.filter(action => stepIds.has(action.stepId))
}

const isOnShow = (step: RecordStep): boolean => !isLeftOver(step) && step.aside !== 'before'

export const isShownStep = (step: RecordStep): boolean => isOnShow(step) && (step.title !== '' || step.origin === 'grouped')

export function stepsOf(journal: Journal, actions: readonly Action[] = journal.actions): StepView[] {
  const byStep = new Map<string, Action[]>()
  for (const action of actions) {
    const list = byStep.get(action.stepId)
    if (list) list.push(action)
    else byStep.set(action.stepId, [action])
  }
  return journal.steps.filter(isShownStep).map(step => {
    const held = byStep.get(step.id) ?? []
    return { id: step.id, title: unspoken(step.title) || workIn(held), status: step.status, learned: step.learned, actions: held }
  })
}

export const isPlanStep = (step: RecordStep): boolean => step.origin === 'plan' && step.title !== '' && isOnShow(step)

export function planOf(journal: Journal): RecordStep[] {
  const stopped = journal.steps.findLastIndex(step => step.aside === 'before')
  return journal.steps.filter((step, index) => isPlanStep(step) && (step.status !== 'completed' || index > stopped))
}

export function givenName(said: string, most: number): string {
  const words = said.replace(CURLY_APOSTROPHE, "'").replace(PLACE_IN_PLAN, '')
  return STATUS_WORD.test(words) || isNews(words) || isStatement(words) ? '' : bigPicture(words, most)
}

const gainOf = ({ adds }: Journal): string => (isUnderWay(adds) ? '' : givenName(adds, ADDS_WORDS))

export const goalOf = (journal: Journal): string => gainOf(journal) || (journal.isGoalUnclear ? '' : shortRequest(journal.goal || journal.request, GOAL_WORDS))

export const hasWork = (journal: Journal): boolean => journal.request !== '' || journal.steps.length > 0 || journal.actions.length > 0

export const isMidTurn = (journal: Journal): boolean => hasWork(journal) && journal.ending === 'none'

export function doingOf(journal: Journal): string {
  const current = journal.steps.find(step => step.id === journal.currentStepId && isInHand(journal, step) && !isSetAside(step) && !step.isFromLastAsk)
  const title = unspoken(current?.title ?? '').replace(PLACE_IN_PLAN, '')
  const plan = planOf(journal)
  if (!title && journal.asked && plan.some(step => step.isFromLastAsk === undefined) && plan.every(step => step.status === 'completed')) return FINISHING
  const asked = instruction(journal.asked)
  const line = (words: string, said: string): string => {
    const short = words ? bigPicture(words, LINE_WORDS) : ''
    return !short || losesMeaning(said, short) ? '' : said.endsWith(CUT) ? `${short}${CUT}` : short
  }
  return line(unspoken(journal.doing), unspoken(journal.doing)) || line((isNamedThing(title) ? '' : doing(title)) || title, title) || line(doing(asked), journal.asked) || WORKING
}
