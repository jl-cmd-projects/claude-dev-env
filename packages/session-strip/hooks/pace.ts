type LabelPace = {
  askedAt: number
  asked: number
  misses: number
  batch: readonly string[]
  milestoneAt: number | null
  finishedStepId: string
  isBusy: boolean
}

export const FRESH_PACE: LabelPace = { askedAt: Number.NEGATIVE_INFINITY, asked: 0, misses: 0, batch: [], milestoneAt: null, finishedStepId: '', isBusy: false }

const LABEL_GAP_MS = 60_000
const MILESTONE_GAP_MS = 10_000
const SETTLE_MS = 1_500
const ACTIONS_PER_LABEL = 5
const LABELS_PER_SESSION = 60
const MOST_MISSES = 4

const isSpent = (pace: LabelPace): boolean => pace.asked >= LABELS_PER_SESSION || pace.misses >= MOST_MISSES

export const queued = (pace: LabelPace, actionId: string): LabelPace => ({ ...pace, batch: isSpent(pace) ? [] : [...pace.batch, actionId] })

export function waitBeforeLabel(pace: LabelPace, now: number): number | null {
  if (isSpent(pace)) return null
  const isMilestone = pace.milestoneAt !== null
  if (!isMilestone && pace.batch.length < ACTIONS_PER_LABEL) return null
  const isNewChange = pace.milestoneAt !== null && pace.milestoneAt > pace.askedAt
  const gap = (isNewChange ? MILESTONE_GAP_MS : LABEL_GAP_MS) * 2 ** pace.misses
  const settledAt = pace.milestoneAt === null ? now : pace.milestoneAt + SETTLE_MS
  return Math.max(0, pace.askedAt + gap - now, settledAt - now)
}
