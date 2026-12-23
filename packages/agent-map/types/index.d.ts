export type AgentMapStatus = 'pending' | 'in_progress' | 'paused' | 'completed'
export type AgentMapEnding = 'none' | 'finished' | 'interrupted'

export type AgentMapStep = {
  id: string
  title: string
  status: AgentMapStatus
}

export type AgentMapJournal = {
  request: string
  steps: readonly AgentMapStep[]
  currentStepId: string
  question: string
  ending: AgentMapEnding
  serial: number
}

export type AgentMapGroup = { kind: 'step' | 'asked'; id: string }
export type AgentMapDrill = { moveId: string; group: AgentMapGroup | null }

declare module 'claude-code' {
  interface PluginState {
    'agent-map': { journal: Shaped<AgentMapJournal>; drill: Shaped<AgentMapDrill> }
  }
}
