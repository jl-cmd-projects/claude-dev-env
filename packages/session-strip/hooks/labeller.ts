import { atom, read, update } from 'claude-code'
import type { EngineInterface } from 'claude-code'

import type { Journal } from '../types'
import type { JournalEvent, Labels } from './journal.ts'
import { labelRequest, labelsFrom } from './labels.ts'
import { FRESH_PACE, queued, waitBeforeLabel } from './pace.ts'
import { isPlanStep } from './view.ts'

type Kept = { read: () => Promise<Journal>; write: (labels: Labels) => Promise<unknown> }

const asked = atom({ plugin: 'session-strip', key: 'asked' } as const, 0)
let pace = FRESH_PACE
let chat = 0

function inBackground($: EngineInterface, work: () => Promise<void>): void {
  void work().catch((error: unknown) => $.ui.log(`labels: ${error instanceof Error ? error.name : typeof error}`, { to: 'debug' }))
}

async function ask($: EngineInterface, kept: Kept, now: number): Promise<void> {
  const { batch, finishedStepId } = pace
  const askedIn = chat
  let isWorded = false
  pace = { ...pace, askedAt: now, asked: pace.asked + 1, batch: [], milestoneAt: null, finishedStepId: '', isBusy: true }
  try {
    await update($, asked, count => count + 1)
    const question = { journal: await kept.read(), batch, finishedStepId }
    const reply = await $.model.complete(labelRequest(question))
    const labels = reply.isAnswered && askedIn === chat ? labelsFrom(reply.text, question) : null
    if (labels) await kept.write(isReplanned(question.journal, await kept.read()) ? { ...labels, moves: [], shortSteps: [] } : labels)
    isWorded = labels !== null
  } finally {
    if (askedIn === chat) pace = { ...pace, isBusy: false, misses: isWorded ? 0 : pace.misses + 1 }
  }
}

async function askWhenDue($: EngineInterface, kept: Kept): Promise<void> {
  const now = await $.clock.now()
  const wait = pace.isBusy ? null : waitBeforeLabel(pace, now)
  if (wait === null) return
  if (wait === 0) {
    await ask($, kept, now).finally(() => inBackground($, () => askWhenDue($, kept)))
    return
  }
  const waitedIn = chat
  pace = { ...pace, isBusy: true }
  $.clock.after(wait, () => {
    if (waitedIn !== chat) return
    pace = { ...pace, isBusy: false }
    inBackground($, () => askWhenDue($, kept))
  })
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
  if (later.ask !== earlier.ask) pace = { ...pace, misses: 0 }
  if (event.kind === 'actionEnded') pace = queued(pace, event.id)
  if (!isMilestone && event.kind !== 'actionEnded') return
  inBackground($, async () => {
    if (isMilestone) {
      const milestoneAt = await $.clock.now()
      pace = { ...pace, milestoneAt, finishedStepId: finishedStepId || pace.finishedStepId }
    }
    await askWhenDue($, kept)
  })
}

export async function resumePace($: EngineInterface): Promise<void> {
  pace = { ...pace, asked: await read($, asked) }
}

export async function forgetPace($: EngineInterface): Promise<void> {
  pace = FRESH_PACE
  chat += 1
  await update($, asked, () => 0)
}
