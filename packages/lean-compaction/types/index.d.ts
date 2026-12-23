export type SavedSkill = { name: string; file: string }

declare module 'claude-code' {
  interface PluginState {
    'lean-compaction': { saved: readonly SavedSkill[] }
  }
}
