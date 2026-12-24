export type Status = 'pending' | 'in_progress' | 'completed'
export type ActionKind = 'look' | 'change' | 'run' | 'helper'
export type ActionOutcome = 'running' | 'passed' | 'failed' | 'stopped'
export type Step = { id: string; content: string; status: Status }
export type Outcome = 'none' | 'stopped' | 'checking' | 'left' | 'unknown' | 'done'
export type State = { steps: readonly Step[]; ask: string; waits: number; waitingOn?: string; outcome: Outcome }
export type RecordStatus = Status | 'paused'
export type StepOrigin = 'plan' | 'past' | 'grouped'
export type Ending = 'none' | 'finished' | 'interrupted'
export type RecordHelper = { id: string; isRunning: boolean }
export type Action = {
  id: string
  ask: number
  stepId: string
  kind: ActionKind
  label: string
  place: string
  attempt: string
  outcome: ActionOutcome
  helpers: readonly RecordHelper[]
  helperCalls: number
  task?: string
}
export type RecordStep = { id: string; title: string; short: string; status: RecordStatus; origin: StepOrigin; learned: string }
export type Now = { sentence: string; age: number }
export type Move = { label: string; stepIds: readonly string[] }
export type Journal = {
  ask: number
  request: string
  goal: string
  adds: string
  moves: readonly Move[]
  now: Now
  doing: string
  steps: readonly RecordStep[]
  actions: readonly Action[]
  currentStepId: string
  learned: string
  question: string
  waitingFor: string
  background?: readonly string[]
  ending: Ending
  serial: number
}

export type DrillGroup = { kind: 'step' | 'part'; id: string }
export type Drill = { moveId: string; group: DrillGroup | null; actionId: string; pages: number; runId: string }

declare module 'claude-code' {
  interface PluginState {
    'session-strip': { state: Shaped<State>; canArchive: boolean; notice: string; journal: Shaped<Journal>; drill: Shaped<Drill> }
  }
}
