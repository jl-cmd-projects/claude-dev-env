export type AgentMapJournal = {
  request: string
  question: string
}

export type AgentMapGroup = { kind: 'asked'; id: string }
export type AgentMapDrill = { group: AgentMapGroup | null }

declare module 'claude-code' {
  interface PluginState {
    'agent-map': { journal: Shaped<AgentMapJournal>; drill: Shaped<AgentMapDrill> }
  }
}
