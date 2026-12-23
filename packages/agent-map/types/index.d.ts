export type AgentMapJournal = { hasRequest: boolean }

declare module 'claude-code' {
  interface PluginState {
    'agent-map': { journal: Shaped<AgentMapJournal> }
  }
}
