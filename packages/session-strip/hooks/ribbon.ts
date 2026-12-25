export const DOTS_SHOWN = 24

export function newest<Item>(items: readonly Item[], room: number, isKept: (item: Item) => boolean): readonly Item[] {
  const start = Math.max(0, items.length - room)
  const kept = items.findIndex(isKept)
  return items.slice(kept === -1 ? start : Math.min(start, kept))
}
