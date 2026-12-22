export type Status = 'pending' | 'in_progress' | 'completed'
export type Step = { id: string; content: string; status: Status }
export type State = { steps: readonly Step[]; ask: string; isStopped: boolean }

declare module 'claude-code' {
  interface PluginState {
    'session-strip': { state: Shaped<State> }
  }
}
