import type { EngineInterface } from 'claude-code'

import type { Journal } from '../types'
import type { JournalEvent, Labels } from './journal.ts'
import { labelRequest, labelsFrom } from './labels.ts'
import { FRESH_PACE, queued, waitBeforeLabel } from './pace.ts'
import { isPlanStep } from './view.ts'

type Kept = { read: () => Promise<Journal>; write: (labels: Labels) => Promise<unknown> }

let pace = FRESH_PACE
let chat = 0
let request = 0
let countKey = ''
let isTurnRunning = false
let asking = new AbortController()
let waiting: { cancel: () => void } | null = null

function inBackground($: EngineInterface, work: () => Promise<void>): void {
  void work().catch((error: unknown) => $.ui.log(`labels: ${error instanceof Error ? error.name : typeof error}`, { to: 'debug' }))
}

function stopWaiting(): void {
  waiting?.cancel()
  waiting = null
}

async function ask($: EngineInterface, kept: Kept, now: number): Promise<void> {
  const { batch, finishedStepId, milestoneAt } = pace
  const askedIn = chat
  const askedAbout = request
  const { signal } = (asking = new AbortController())
  let isWorded = false
  pace = { ...pace, askedAt: now, asked: pace.asked + 1, batch: [], milestoneAt: null, finishedStepId: '', isBusy: true }
  try {
    await $.store.set(countKey, pace.asked)
    const question = { journal: await kept.read(), batch, finishedStepId }
    const reply = await $.model.complete(labelRequest(question), { signal })
    const labels = reply.isAnswered && askedIn === chat ? labelsFrom(reply.text, question, await kept.read()) : null
    if (labels) await kept.write(labels)
    isWorded = labels !== null
  } finally {
    if (askedIn === chat) {
      pace = isWorded
        ? { ...pace, isBusy: false, misses: 0 }
        : {
            ...pace,
            isBusy: false,
            misses: signal.aborted ? pace.misses : pace.misses + 1,
            batch: [...batch, ...pace.batch],
            milestoneAt: pace.milestoneAt ?? milestoneAt,
            finishedStepId: pace.finishedStepId || (askedAbout === request ? finishedStepId : ''),
          }
    }
  }
}

async function askWhenDue($: EngineInterface, kept: Kept): Promise<void> {
  const now = await $.clock.now()
  const wait = pace.isBusy || !isTurnRunning ? null : waitBeforeLabel(pace, now)
  if (wait === null) return
  stopWaiting()
  if (wait === 0) {
    await ask($, kept, now).finally(() => inBackground($, () => askWhenDue($, kept)))
    return
  }
  waiting = $.clock.after(wait, () => inBackground($, () => askWhenDue($, kept)))
}

function finishedIn(earlier: Journal, later: Journal): string {
  const open = new Set(earlier.steps.filter(step => step.status !== 'completed').map(step => step.id))
  return later.steps.findLast(step => step.status === 'completed' && open.has(step.id))?.id ?? ''
}

function isReplanned(earlier: Journal, later: Journal): boolean {
  const titles = new Map(earlier.steps.map(step => [step.id, step.title]))
  return later.steps.some(step => isPlanStep(step) && titles.get(step.id) !== step.title)
}

/** Asks the small model for plain words in the background after a change worth naming, within the limits in pace.ts. */
export function wordAfter($: EngineInterface, event: JournalEvent, earlier: Journal, later: Journal, kept: Kept): void {
  if (event.kind === 'labelled') return
  const finishedStepId = finishedIn(earlier, later)
  const isMilestone = later.ask !== earlier.ask || finishedStepId !== '' || isReplanned(earlier, later)
  if (later.ask !== earlier.ask) {
    pace = { ...pace, misses: 0, finishedStepId: '' }
    request += 1
  }
  if (event.kind === 'actionEnded') pace = queued(pace, event.id)
  if (!isMilestone && event.kind !== 'actionEnded' && event.kind !== 'turnStarted') return
  inBackground($, async () => {
    if (isMilestone) {
      const milestoneAt = await $.clock.now()
      pace = { ...pace, milestoneAt, finishedStepId: finishedStepId || pace.finishedStepId }
    }
    await askWhenDue($, kept)
  })
}

/** Reads the chat's own count at each turn, because a chat can be resumed after it was closed in the middle of one. */
export async function turnOpens($: EngineInterface): Promise<void> {
  countKey = `asked:${await $.session.id()}`
  const asked = Number((await $.store.get(countKey)) ?? 0)
  pace = { ...pace, asked }
  isTurnRunning = true
}

/** Drops a question still out when a turn ends, because Claude Code starts the next message only after it settles. */
export function turnCloses(): void {
  isTurnRunning = false
  asking.abort()
  stopWaiting()
}

export function forgetPace(): void {
  turnCloses()
  pace = FRESH_PACE
  chat += 1
}
