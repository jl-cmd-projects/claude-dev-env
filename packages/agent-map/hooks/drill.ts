import type { AgentMapAction, AgentMapDrill, AgentMapGroup, AgentMapJournal } from '../types'
import { partsOf } from './ribbon'
import type { Part } from './ribbon'
import { actionsOf, stepsOf } from './view'

export type GroupView = { learned: string; actions: readonly AgentMapAction[] }

export const TILES_PER_PAGE = 5
export const BEADS_PER_PAGE = 24
export const ROWS_PER_PAGE = 6
export const LONG_RUN = 6
export const CLOSED: AgentMapDrill = { moveId: '', group: null, actionId: '', pages: 1, runId: '' }

const within = (drill: AgentMapDrill): AgentMapDrill => ({ ...CLOSED, moveId: drill.moveId })

const paged = (drill: AgentMapDrill): AgentMapDrill => ({ ...within(drill), pages: drill.pages })

export const isClosed = (drill: AgentMapDrill): boolean => drill.moveId === '' && drill.group === null
export const isOpened = (drill: AgentMapDrill, group: AgentMapGroup): boolean => drill.group?.kind === group.kind && drill.group.id === group.id

export const pressAllSteps = (): AgentMapDrill => CLOSED
export const pressMove = (moveId: string) => (drill: AgentMapDrill): AgentMapDrill => (drill.moveId === moveId ? CLOSED : { ...CLOSED, moveId })
export const pressGroup = (group: AgentMapGroup) => (drill: AgentMapDrill): AgentMapDrill => ({ ...within(drill), group: isOpened(drill, group) && drill.actionId === '' ? null : group })
export const pressMark = (action: AgentMapAction) => (drill: AgentMapDrill): AgentMapDrill =>
  drill.actionId === action.id ? { ...paged(drill), runId: drill.runId } : { ...paged(drill), runId: drill.runId, group: { kind: 'step', id: action.stepId }, actionId: action.id }
export const pressRun = (runId: string) => (drill: AgentMapDrill): AgentMapDrill => ({ ...paged(drill), runId })
export const pressFold = paged
export const pressPart = (part: Part) => (drill: AgentMapDrill): AgentMapDrill => {
  const [only, ...others] = part.actions
  return only && others.length === 0 ? pressMark(only)(drill) : pressGroup({ kind: 'part', id: part.id })(drill)
}
export const pressStuck = (action: AgentMapAction, moveId: string) => (): AgentMapDrill => ({ ...CLOSED, moveId, group: { kind: 'step', id: action.stepId }, actionId: action.id })
export const pressAction = (actionId: string) => (drill: AgentMapDrill): AgentMapDrill => ({ ...drill, actionId: drill.actionId === actionId ? '' : actionId })
export const showEarlier = (drill: AgentMapDrill): AgentMapDrill => ({ ...drill, pages: drill.pages + 1 })

export function groupOf(journal: AgentMapJournal, group: AgentMapGroup): GroupView | null {
  switch (group.kind) {
    case 'step': {
      const step = stepsOf(journal).find(each => each.id === group.id)
      return step ? { learned: step.learned, actions: step.actions } : null
    }
    case 'part': {
      const part = partsOf(actionsOf(journal)).find(each => each.id === group.id)
      return part ? { learned: '', actions: part.actions } : null
    }
    case 'asked':
      return { learned: '', actions: [] }
  }
}

export function newest<Item>(items: readonly Item[], room: number, isKept: (item: Item) => boolean): { shown: readonly Item[]; earlier: number } {
  const start = Math.max(0, items.length - room)
  const kept = items.findIndex(isKept)
  const from = kept === -1 ? start : Math.min(start, kept)
  return { shown: items.slice(from), earlier: from }
}
