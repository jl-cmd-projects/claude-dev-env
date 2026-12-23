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
  place: string
  outcome: AgentMapOutcome
}

export type AgentMapStep = {
  id: string
  title: string
  status: AgentMapStatus
  origin: AgentMapOrigin
  learned: string
}

export type AgentMapNow = { sentence: string; age: number }

export type AgentMapJournal = {
  request: string
  goal: string
  now: AgentMapNow
  steps: readonly AgentMapStep[]
  actions: readonly AgentMapAction[]
  currentStepId: string
  learned: string
  question: string
  ending: AgentMapEnding
  serial: number
}

export type AgentMapGroup = { kind: 'step' | 'part' | 'asked'; id: string }
export type AgentMapDrill = { moveId: string; group: AgentMapGroup | null; actionId: string; pages: number; runId: string }

declare module 'claude-code' {
  interface PluginState {
    'agent-map': { journal: Shaped<AgentMapJournal>; drill: Shaped<AgentMapDrill> }
  }
}
