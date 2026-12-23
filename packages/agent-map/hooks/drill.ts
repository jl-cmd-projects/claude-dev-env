import type { AgentMapDrill, AgentMapGroup } from '../types'

export const CLOSED: AgentMapDrill = { group: null }

const isOpened = (drill: AgentMapDrill, group: AgentMapGroup): boolean => drill.group?.kind === group.kind && drill.group.id === group.id

export const pressGroup = (group: AgentMapGroup) => (drill: AgentMapDrill): AgentMapDrill => ({ ...drill, group: isOpened(drill, group) ? null : group })
