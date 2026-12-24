export type Status = 'pending' | 'in_progress' | 'completed'
export type ActionKind = 'look' | 'change' | 'run' | 'helper'
export type ActionOutcome = 'running' | 'passed' | 'failed' | 'stopped'
export type Step = { id: string; content: string; status: Status }
export type Outcome = 'none' | 'stopped' | 'checking' | 'left' | 'unknown' | 'done'
export type State = { steps: readonly Step[]; ask: string; waits: number; waitingOn?: string; outcome: Outcome }

declare module 'claude-code' {
  interface PluginState {
    'session-strip': { state: Shaped<State>; canArchive: boolean; notice: string }
  }
}
