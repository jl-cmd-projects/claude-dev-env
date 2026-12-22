import type { AgentMapAction, AgentMapDrill, AgentMapGroup, AgentMapJournal, AgentMapView } from '../types'
import { partsOf } from './ribbon'
import type { Part } from './ribbon'
import { actionsOf, placesOf, scoreActions, scoresOf, stepsOf } from './view'

export type GroupView = { title: string; learned: string; actions: readonly AgentMapAction[] }
type Overview = Exclude<AgentMapView, 'map'>

export const TILES_PER_PAGE = 5
export const BEADS_PER_PAGE = 24
export const ROWS_PER_PAGE = 6
export const LONG_RUN = 6
export const CLOSED: AgentMapDrill = { view: 'map', moveId: '', group: null, actionId: '', pages: 1, runId: '', isWhole: false }
export const VIEWS: Record<Overview, string> = { plan: 'Plan', timeline: 'Timeline', places: 'Places', scoreboard: 'Scoreboard', branches: 'Branches' }
export const VIEW_ORDER = Object.keys(VIEWS) as Overview[]

const within = (drill: AgentMapDrill): AgentMapDrill => ({ ...CLOSED, view: drill.view, moveId: drill.moveId })

export const isClosed = (drill: AgentMapDrill): boolean => drill.view === 'map' && drill.moveId === '' && drill.group === null
export const isOpened = (drill: AgentMapDrill, group: AgentMapGroup): boolean => drill.group?.kind === group.kind && drill.group.id === group.id

export const pressAllSteps = (drill: AgentMapDrill): AgentMapDrill => (isClosed(drill) ? { ...CLOSED, view: 'plan' } : CLOSED)
export const pressView = (view: AgentMapView) => (): AgentMapDrill => ({ ...CLOSED, view })
export const pressMove = (moveId: string) => (drill: AgentMapDrill): AgentMapDrill => (drill.moveId === moveId ? CLOSED : { ...CLOSED, moveId })
export const pressGroup = (group: AgentMapGroup) => (drill: AgentMapDrill): AgentMapDrill => ({ ...within(drill), group: isOpened(drill, group) && drill.actionId === '' ? null : group })
export const pressMark = (action: AgentMapAction) => (drill: AgentMapDrill): AgentMapDrill =>
  drill.actionId === action.id ? { ...within(drill), pages: drill.pages, runId: drill.runId } : { ...within(drill), pages: drill.pages, runId: drill.runId, group: { kind: 'step', id: action.stepId }, actionId: action.id }
export const pressRun = (runId: string) => (drill: AgentMapDrill): AgentMapDrill => ({ ...within(drill), pages: drill.pages, runId })
export const pressFold = (drill: AgentMapDrill): AgentMapDrill => ({ ...within(drill), pages: drill.pages })
export const pressWhole = (drill: AgentMapDrill): AgentMapDrill => ({ ...drill, isWhole: !drill.isWhole })
export const pressPart = (part: Part) => (drill: AgentMapDrill): AgentMapDrill => {
  const [only, ...others] = part.actions
  return only && others.length === 0 ? pressMark(only)(drill) : pressGroup({ kind: 'part', id: part.id })(drill)
}
export const pressStuck = (action: AgentMapAction, moveId: string) => (): AgentMapDrill => ({ ...CLOSED, moveId, group: { kind: 'step', id: action.stepId }, actionId: action.id })
export const pressAction = (actionId: string) => (drill: AgentMapDrill): AgentMapDrill => ({ ...drill, actionId: drill.actionId === actionId ? '' : actionId, isWhole: false })
export const showEarlier = (drill: AgentMapDrill): AgentMapDrill => ({ ...drill, pages: drill.pages + 1 })

export function groupOf(journal: AgentMapJournal, group: AgentMapGroup): GroupView | null {
  switch (group.kind) {
    case 'step': {
      const step = stepsOf(journal).find(each => each.id === group.id)
      return step ? { title: step.title, learned: step.learned, actions: step.actions } : null
    }
    case 'part': {
      const part = partsOf(actionsOf(journal)).find(each => each.id === group.id)
      return part ? { title: part.label, learned: '', actions: part.actions } : null
    }
    case 'place': {
      const place = placesOf(journal).find(each => each.id === group.id)
      return place ? { title: place.id, learned: '', actions: place.actions } : null
    }
    case 'score': {
      const words = scoresOf(journal).find(score => score.id === group.id)?.words ?? ''
      return { title: words.charAt(0).toUpperCase() + words.slice(1), learned: '', actions: scoreActions(journal, group.id) }
    }
  }
}

export function newest<Item>(items: readonly Item[], room: number, isKept: (item: Item) => boolean): { shown: readonly Item[]; earlier: number } {
  const start = Math.max(0, items.length - room)
  const kept = items.findIndex(isKept)
  const from = kept === -1 ? start : Math.min(start, kept)
  return { shown: items.slice(from), earlier: from }
}
