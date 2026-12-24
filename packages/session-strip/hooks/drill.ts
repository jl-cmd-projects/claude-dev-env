import type { Action, Drill, DrillGroup, Journal } from '../types'
import { partsOf } from './ribbon.ts'
import type { Part } from './ribbon.ts'
import { actionsOf, stepsOf } from './view.ts'

export type GroupView = { learned: string; actions: readonly Action[] }

export const TILES_PER_PAGE = 5
export const BEADS_PER_PAGE = 24
export const ROWS_PER_PAGE = 6
export const LONG_RUN = 6
export const CLOSED: Drill = { moveId: '', group: null, actionId: '', pages: 1, runId: '' }

const within = (drill: Drill): Drill => ({ ...CLOSED, moveId: drill.moveId })

const paged = (drill: Drill): Drill => ({ ...within(drill), pages: drill.pages })

export const isClosed = (drill: Drill): boolean => drill.moveId === '' && drill.group === null
export const isOpened = (drill: Drill, group: DrillGroup): boolean => drill.group?.kind === group.kind && drill.group.id === group.id

export const pressClose = (): Drill => CLOSED
export const pressMove = (moveId: string) => (drill: Drill): Drill => (drill.moveId === moveId ? CLOSED : { ...CLOSED, moveId })
export const pressGroup = (group: DrillGroup) => (drill: Drill): Drill => ({ ...within(drill), group: isOpened(drill, group) && drill.actionId === '' ? null : group })
export const pressMark = (action: Action) => (drill: Drill): Drill =>
  drill.actionId === action.id ? { ...paged(drill), runId: drill.runId } : { ...paged(drill), runId: drill.runId, group: { kind: 'step', id: action.stepId }, actionId: action.id }
export const pressRun = (runId: string) => (drill: Drill): Drill => ({ ...paged(drill), runId })
export const pressFold = paged
export const pressPart = (part: Part) => (drill: Drill): Drill => {
  const [only, ...others] = part.actions
  return only && others.length === 0 ? pressMark(only)(drill) : pressGroup({ kind: 'part', id: part.id })(drill)
}
export const pressAction = (actionId: string) => (drill: Drill): Drill => ({ ...drill, actionId: drill.actionId === actionId ? '' : actionId })
export const showEarlier = (drill: Drill): Drill => ({ ...drill, pages: drill.pages + 1 })

export function groupOf(journal: Journal, group: DrillGroup): GroupView | null {
  switch (group.kind) {
    case 'step': {
      const step = stepsOf(journal).find(each => each.id === group.id)
      return step ? { learned: step.learned, actions: step.actions } : null
    }
    case 'part': {
      const part = partsOf(actionsOf(journal)).find(each => each.id === group.id)
      return part ? { learned: '', actions: part.actions } : null
    }
  }
}

export function newest<Item>(items: readonly Item[], room: number, isKept: (item: Item) => boolean): { shown: readonly Item[]; earlier: number } {
  const start = Math.max(0, items.length - room)
  const kept = items.findIndex(isKept)
  const from = kept === -1 ? start : Math.min(start, kept)
  return { shown: items.slice(from), earlier: from }
}
