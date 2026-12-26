export type Status = 'pending' | 'in_progress' | 'completed'
export type ActionKind = 'look' | 'change' | 'run' | 'helper'
export type ActionOutcome = 'running' | 'passed' | 'failed' | 'stopped'
export type Step = { id: string; content: string; status: Status }
export type Outcome = 'none' | 'stopped' | 'checking' | 'left' | 'unknown' | 'done'
export type State = { steps: readonly Step[]; ask: string; waits: number; waitingOn?: string; waitingFor?: string; stuckOn?: string; outcome: Outcome }
export type OtherSession = { id: string; name: string; isBusy: boolean; isAsker: boolean; isToldOnly?: boolean }
export type RecordStatus = Status | 'paused'
export type StepOrigin = 'plan' | 'past' | 'grouped'
export type Ending = 'none' | 'finished' | 'interrupted'
export type RecordHelper = { id: string; isRunning: boolean }
export type Setback = { id: string; outcome: ActionOutcome }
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
  setbacks: readonly Setback[]
  isRefused?: boolean
  reason?: string
}
export type RecordStep = {
  id: string
  title: string
  short: string
  status: RecordStatus
  origin: StepOrigin
  learned: string
  isFromBefore?: boolean
  isInterrupted?: boolean
  isFromLastAsk?: boolean
  aside?: '' | 'now' | 'before'
}
export type Now = { sentence: string; age: number }
export type Move = { label: string; stepIds: readonly string[] }
export type Journal = {
  ask: number
  request: string
  goal: string
  isGoalUnclear?: boolean
  asked: string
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
  ending: Ending
  serial: number
  actionBefore?: string
}
export type DrillAnchor = { edge: 'start' | 'end' | 'center'; index: number }
export type StatusPanel = '' | 'waiting' | 'halted'
export type Drill = { moveId: string; isPlan?: boolean; stepId: string; partId: string; runId: string; actionId: string; pages: number; dotPages: number; anchor?: DrillAnchor; isAskOpen?: boolean; panel?: StatusPanel }

declare module 'claude-code' {
  interface PluginState {
    'session-strip': { state: Shaped<State>; journal: Shaped<Journal>; drill: Drill; canArchive: boolean; notice: string; sessions: Shaped<readonly OtherSession[]> }
  }
}
