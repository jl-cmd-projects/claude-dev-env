export const DOTS_SHOWN = 24

export function newest<Item>(items: readonly Item[], room: number, isKept: (item: Item) => boolean): readonly Item[] {
  if (room <= 0) return []
  const start = Math.max(0, items.length - room)
  const kept = items.findIndex(isKept)
  if (kept === -1 || kept >= start) return items.slice(start)
  return room === 1 ? [items[kept]!] : [items[kept]!, ...items.slice(items.length - (room - 1))]
}
