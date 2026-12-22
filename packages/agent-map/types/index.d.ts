export type AgentMapKind = 'look' | 'change' | 'run' | 'helper'
export type AgentMapOutcome = 'running' | 'passed' | 'failed' | 'stopped'
export type AgentMapStatus = 'pending' | 'in_progress' | 'paused' | 'completed'
export type AgentMapOrigin = 'plan' | 'past' | 'grouped'
export type AgentMapEnding = 'none' | 'finished' | 'interrupted'

export type AgentMapHelper = { id: string; isRunning: boolean }

export type AgentMapAction = {
  id: string
  ask: number
  stepId: string
  kind: AgentMapKind
  label: string
  doing: string
  place: string
  detail: string
  report: string
  outcome: AgentMapOutcome
  helpers: readonly AgentMapHelper[]
  helperCalls: number
}

export type AgentMapStep = {
  id: string
  title: string
  short: string
  status: AgentMapStatus
  origin: AgentMapOrigin
  learned: string
}

export type AgentMapNow = { sentence: string; age: number }

export type AgentMapMove = { label: string; stepIds: readonly string[] }

export type AgentMapJournal = {
  ask: number
  request: string
  goal: string
  adds: string
  moves: readonly AgentMapMove[]
  now: AgentMapNow
  doing: string
  steps: readonly AgentMapStep[]
  actions: readonly AgentMapAction[]
  currentStepId: string
  learned: string
  question: string
  waitingFor: string
  answer: string
  ending: AgentMapEnding
  serial: number
}

export type AgentMapView = 'map' | 'plan' | 'timeline' | 'places' | 'scoreboard' | 'branches'
export type AgentMapScore = 'learned' | 'change' | 'run' | 'failed' | 'asked'
export type AgentMapGroup = { kind: 'step' | 'part' | 'place'; id: string } | { kind: 'score'; id: AgentMapScore }
export type AgentMapDrill = { view: AgentMapView; moveId: string; group: AgentMapGroup | null; actionId: string; pages: number; runId: string; isWhole: boolean }

declare module 'claude-code' {
  interface PluginState {
    'agent-map': { journal: Shaped<AgentMapJournal>; drill: Shaped<AgentMapDrill> }
  }
}
