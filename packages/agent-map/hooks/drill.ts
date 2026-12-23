import type { AgentMapDrill, AgentMapGroup } from '../types'

export const CLOSED: AgentMapDrill = { moveId: '', group: null }

export const isClosed = (drill: AgentMapDrill): boolean => drill.moveId === '' && drill.group === null
export const isOpened = (drill: AgentMapDrill, group: AgentMapGroup): boolean => drill.group?.kind === group.kind && drill.group.id === group.id

export const pressAllSteps = (): AgentMapDrill => CLOSED
export const pressMove = (moveId: string) => (drill: AgentMapDrill): AgentMapDrill => (drill.moveId === moveId ? CLOSED : { ...CLOSED, moveId })
export const pressGroup = (group: AgentMapGroup) => (drill: AgentMapDrill): AgentMapDrill => ({ ...drill, group: isOpened(drill, group) ? null : group })
