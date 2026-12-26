import type { Drill, DrillAnchor } from '../types'
import type { StepView } from './view.ts'

export const ROWS_PER_PAGE = 6
export const CLOSED: Drill = { moveId: '', stepId: '', partId: '', runId: '', actionId: '', pages: 1, dotPages: 1, panel: '' }

export const drillFrom = (saved: Partial<Drill>): Drill => ({
  ...CLOSED,
  ...saved,
  panel: saved.panel === 'waiting' || saved.panel === 'halted' ? saved.panel : '',
})

export const pageSize = (pages: number): number => ROWS_PER_PAGE * pages
export const isOpen = (drill: Drill, moveId: string, isPlan: boolean): boolean => drill.moveId === moveId && (drill.isPlan === undefined || drill.isPlan === isPlan)

export const pressClose = (): Drill => CLOSED
export const pressNeeds = (drill: Drill): Drill => (drill.isAskOpen ? CLOSED : { ...CLOSED, isAskOpen: true })
export const pressWaiting = (current: Drill): Drill => (current.panel === 'waiting' ? CLOSED : { ...CLOSED, panel: 'waiting' })
export const pressHalted = (current: Drill): Drill => (current.panel === 'halted' ? CLOSED : { ...CLOSED, panel: 'halted' })
export const pressStuck = (moveId: string, actionId: string, isPlan?: boolean, anchor?: DrillAnchor) => (drill: Drill): Drill =>
  isOpen(drill, moveId, isPlan ?? false) && drill.actionId === actionId
    ? CLOSED
    : { ...CLOSED, moveId, actionId, ...(isPlan === undefined ? {} : { isPlan }), ...(anchor === undefined ? {} : { anchor }) }
export const pressMove = (moveId: string, isPlan?: boolean) => (drill: Drill): Drill =>
  isOpen(drill, moveId, isPlan ?? false) ? CLOSED : { ...CLOSED, moveId, ...(isPlan === undefined ? {} : { isPlan }) }
export const pressStep = (stepId: string, actionIds?: readonly string[]) => (drill: Drill): Drill => {
  const isClosing = drill.stepId === stepId
  const keeps = isClosing || !actionIds || (drill.actionId !== '' && actionIds.includes(drill.actionId))
  const keepsRun = isClosing || !actionIds || (drill.runId !== '' && actionIds.includes(drill.runId))
  return { ...drill, partId: '', stepId: isClosing ? '' : stepId, actionId: keeps ? drill.actionId : '', runId: keepsRun ? drill.runId : '' }
}
export const pressPart = (partId: string) => (drill: Drill): Drill => ({ ...drill, partId: drill.partId === partId ? '' : partId })
export const pressRun = (runId: string, actionId = '') => (drill: Drill): Drill => ({ ...drill, runId, ...(actionId ? { actionId } : {}) })
export const foldRun = (heldIds: readonly string[]) => (drill: Drill): Drill => ({ ...drill, runId: '', actionId: heldIds.includes(drill.actionId) ? '' : drill.actionId })
export const pressAction = (actionId: string) => (drill: Drill): Drill => ({ ...drill, actionId: drill.actionId === actionId ? '' : actionId })
export const showMore = (drill: Drill): Drill => ({ ...drill, pages: drill.pages + 1, anchor: undefined })
export const showOlder = (drill: Drill): Drill => ({ ...drill, dotPages: drill.dotPages + 1 })
export const anchorAt = (edge: DrillAnchor['edge'], index: number) => (drill: Drill): Drill => ({ ...drill, anchor: { edge, index } })

export type Shown = { steps: readonly StepView[]; from: number; hasEarlier: boolean; hasLater: boolean }

export function shownOf(steps: readonly StepView[], pages: number, most = pageSize(pages), anchor?: DrillAnchor): Shown {
  const room = Math.min(pageSize(pages), most)
  const maxFrom = Math.max(0, steps.length - room)
  let from: number
  if (anchor) {
    const start = anchor.edge === 'start' ? anchor.index : anchor.edge === 'end' ? anchor.index - room + 1 : anchor.index - Math.floor(room / 2)
    from = Math.max(0, Math.min(start, maxFrom))
  } else {
    const underWay = steps.findIndex(step => step.status === 'in_progress')
    const lead = underWay === -1 ? steps.findIndex(step => step.status !== 'completed') : underWay
    const centre = lead === -1 ? steps.length - 1 : lead
    from = Math.max(0, Math.min(centre - Math.floor(room / 2), maxFrom))
  }
  return { steps: steps.slice(from, from + room), from, hasEarlier: from > 0, hasLater: from + room < steps.length }
}
