import type { Action, ActionKind } from '../types'
import { fewWords } from './plain.ts'
import { STEP_WORDS } from './view.ts'

export type Part = { id: string; label: string; actions: readonly Action[] }

export const LONG_RUN = 6
export const DOTS_PER_PAGE = 24

const VERBS: Record<ActionKind, string> = { look: 'Read', change: 'Edit', run: 'Run', helper: 'Use' }
const NOUNS: Record<string, string> = { 'Command line': 'commands', 'Automatic checks': 'checks', 'Version history': 'history', GitHub: 'GitHub' }

const nounOf = (place: string): string => NOUNS[place] ?? place.replace(/ folder$/, '').toLowerCase()
const partIdOf = (action: Action): string => [action.stepId, action.kind, action.place, ...(action.place === 'Command line' ? [action.id] : [])].join('|')

function labelOfPart(actions: readonly Action[]): string {
  const [first] = actions
  if (!first) return ''
  const isAlike = actions.every(action => action.label === first.label)
  return isAlike ? first.label : fewWords(`${VERBS[first.kind]} ${nounOf(first.place)}`, STEP_WORDS)
}

export function partsOf(actions: readonly Action[]): Part[] {
  const held = new Map<string, Action[]>()
  for (const action of actions) {
    const id = partIdOf(action)
    const list = held.get(id)
    if (list) list.push(action)
    else held.set(id, [action])
  }
  return [...held].map(([id, own]) => ({ id, label: labelOfPart(own), actions: own }))
}

const continues = (earlier: Action | undefined, action: Action): boolean =>
  earlier !== undefined && action.kind !== 'helper' && earlier.kind === action.kind && (earlier.outcome === 'failed') === (action.outcome === 'failed')

export function runsOf(actions: readonly Action[]): Action[][] {
  const runs: Action[][] = []
  for (const [index, action] of actions.entries()) {
    if (continues(actions[index - 1], action)) runs.at(-1)?.push(action)
    else runs.push([action])
  }
  return runs
}

export function paged<Item>(items: readonly Item[], size: number, page: number): readonly Item[] {
  const end = items.length - ((page - 1) % Math.max(1, Math.ceil(items.length / size))) * size
  return items.slice(Math.max(0, end - size), end)
}

export function newest<Item>(items: readonly Item[], room: number, isKept: (item: Item) => boolean): readonly Item[] {
  if (room <= 0) return []
  const start = Math.max(0, items.length - room)
  const kept = items.findIndex(isKept)
  if (kept === -1 || kept >= start) return items.slice(start)
  return room === 1 ? [items[kept]!] : [items[kept]!, ...items.slice(items.length - (room - 1))]
}
