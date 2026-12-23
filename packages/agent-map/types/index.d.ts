export type AgentMapKind = 'look' | 'change' | 'run' | 'helper'
export type AgentMapOutcome = 'running' | 'passed' | 'failed' | 'stopped'
export type AgentMapStatus = 'pending' | 'in_progress' | 'paused' | 'completed'
export type AgentMapOrigin = 'plan' | 'past' | 'grouped'
export type AgentMapEnding = 'none' | 'finished' | 'interrupted'

export type AgentMapAction = {
  id: string
  stepId: string
  kind: AgentMapKind
  label: string
  outcome: AgentMapOutcome
}

export type AgentMapStep = {
  id: string
  title: string
  status: AgentMapStatus
  origin: AgentMapOrigin
}

export type AgentMapJournal = {
  request: string
  steps: readonly AgentMapStep[]
  actions: readonly AgentMapAction[]
  currentStepId: string
  question: string
  ending: AgentMapEnding
  serial: number
}

export type AgentMapGroup = { kind: 'step' | 'asked'; id: string }
export type AgentMapDrill = { moveId: string; group: AgentMapGroup | null; actionId: string; pages: number }

declare module 'claude-code' {
  interface PluginState {
    'agent-map': { journal: Shaped<AgentMapJournal>; drill: Shaped<AgentMapDrill> }
  }
}
