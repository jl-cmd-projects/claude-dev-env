import type { Drill } from '../types'
import type { StepView } from './view.ts'

const ROWS_PER_PAGE = 6
export const CLOSED: Drill = { moveId: '', moveLabel: '', actionId: '', pages: 1, shift: 0 }

export const pageSize = (pages: number): number => ROWS_PER_PAGE * pages
export const isOpen = (drill: Drill, moveId: string, moveLabel: string): boolean => drill.moveId === moveId && (!drill.moveLabel || drill.moveLabel === moveLabel)

export const pressClose = (): Drill => CLOSED
export const pressMove = (moveId: string, moveLabel = '') => (drill: Drill): Drill => (isOpen(drill, moveId, moveLabel) ? CLOSED : { ...CLOSED, moveId, moveLabel })
export const pressAction = (actionId: string) => (drill: Drill): Drill => ({ ...drill, actionId: drill.actionId === actionId ? '' : actionId })
export const showMore = (drill: Drill): Drill => ({ ...drill, pages: drill.pages + 1 })
export const shiftBy = (delta: number) => (drill: Drill): Drill => ({ ...drill, shift: (drill.shift ?? 0) + delta })

export type Shown = { steps: readonly StepView[]; hasEarlier: boolean; hasLater: boolean }

export function shownOf(steps: readonly StepView[], pages: number, most = pageSize(pages), shift = 0): Shown {
  const room = Math.min(pageSize(pages), most)
  const underWay = steps.findIndex(step => step.status === 'in_progress')
  const lead = underWay === -1 ? steps.findIndex(step => step.status !== 'completed') : underWay
  const centre = (lead === -1 ? steps.length - 1 : lead) + shift
  const from = Math.max(0, Math.min(centre - Math.floor(room / 2), steps.length - room))
  return { steps: steps.slice(from, from + room), hasEarlier: from > 0, hasLater: from + room < steps.length }
}
