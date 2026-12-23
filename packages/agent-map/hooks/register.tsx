import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { AgentMapDrill } from '../types'
import { SENTENCE_LIMIT, attemptOf, doingOf, helperOf, helperStarted, isDrawn, kindAtEnd, kindAtStart, labelOf, outcomeOf, placeOf, planChange, questionOf } from './calls'
import type { PlanChange, ToolAnswer, ToolCall } from './calls'
import { drawMap } from './draw'
import { CLOSED, isClosed } from './drill'
import { LEARNED_LIMIT, record } from './journal'
import type { JournalEvent } from './journal'
import { labelRequest, labelsFrom } from './labels'
import { FRESH_PACE, queued, waitBeforeLabel } from './pace'
import { closingQuestion, finding, firstSentence, intention, requestWords } from './plain'
import { boundedHead } from './redact'
import type { Press } from './scene'
import { EMPTY_JOURNAL } from './steps'
import { safeLine } from './text'
import { hasContent, isMapOpen } from './view'

const journal = atom({ plugin: 'agent-map', key: 'journal' } as const, EMPTY_JOURNAL, { shape: 'journal-4' })
const drill = atom({ plugin: 'agent-map', key: 'drill' } as const, CLOSED, { shape: 'drill-7' })

const OWN_ROW = 'agent-map'
const SIBLING_ROW = 'session-strip'
const REQUEST_LIMIT = 500
const HELPER_NAME_LIMIT = 90
const AUTOMATED_ORIGINS = new Set<string>(['task-notification', 'scheduled-trigger', 'peer', 'peer-send-message', 'plugin', 'auto-continuation'])
const WAITING_WORDS: Record<string, string> = { 'permission prompt': 'Permission needed', 'input needed': 'Your answer is needed' }
const WAITING_FOR_ANYTHING = 'Waiting for you'

const apply = ($: EngineInterface, event: JournalEvent) => update($, journal, current => record(current, event))
const pressing = ($: EngineInterface): Press => (next: (current: AgentMapDrill) => AgentMapDrill) => () => update($, drill, next)

let pace = FRESH_PACE
let sessionsEnded = 0

const logFault = ($: EngineInterface) => (error: unknown): null => {
  $.ui.log(`labels: ${error instanceof Error ? error.name : typeof error}`, { to: 'debug' })
  return null
}

async function askForLabels($: EngineInterface, now: number): Promise<void> {
  const { batch, finishedStepId } = pace
  pace = { ...pace, askedAt: now, asked: pace.asked + 1, batch: [], milestoneAt: null, finishedStepId: '', isBusy: true }
  const askedIn = sessionsEnded
  const question = { journal: await read($, journal), batch, finishedStepId }
  const reply = await $.model.complete(labelRequest(question)).catch(logFault($))
  if (askedIn !== sessionsEnded) return
  const labels = reply?.isAnswered ? labelsFrom(reply.text, question) : null
  pace = { ...pace, isBusy: false, misses: labels ? 0 : pace.misses + 1 }
  if (labels) await apply($, labels)
}

async function label($: EngineInterface): Promise<void> {
  const now = await $.clock.now()
  const wait = pace.isBusy ? null : waitBeforeLabel(pace, now)
  if (wait === null) return
  if (wait === 0) {
    await askForLabels($, now)
    return label($)
  }
  pace = { ...pace, isBusy: true }
  $.clock.after(wait, () => {
    pace = { ...pace, isBusy: false }
    labelInBackground($)
  })
}

const labelInBackground = ($: EngineInterface): void => void label($).catch(logFault($))

async function labelMilestone($: EngineInterface, finishedStepId: string): Promise<void> {
  pace = { ...pace, milestoneAt: await $.clock.now(), finishedStepId }
  labelInBackground($)
}

async function changePlan($: EngineInterface, change: PlanChange): Promise<void> {
  const before = await read($, journal)
  await apply($, change)
  const after = await read($, journal)
  const earlier = new Map(before.steps.map(step => [step.id, step]))
  const finished = after.steps.findLast(step => step.status === 'completed' && earlier.get(step.id)?.status !== 'completed')
  const isReworded = after.steps.some(step => step.title !== '' && step.title !== earlier.get(step.id)?.title)
  if (!finished && !isReworded) return
  await labelMilestone($, finished?.id ?? pace.finishedStepId)
}

export const register: Register = on => {
  on('session.end', async ($, e, next) => {
    await update($, journal, () => EMPTY_JOURNAL)
    await update($, drill, () => CLOSED)
    pace = FRESH_PACE
    sessionsEnded += 1
    return next(e)
  })

  on('prompt.submit', async ($, e, next) => {
    if (AUTOMATED_ORIGINS.has(e.origin.kind) || e.isMeta) return next(e)
    const isCommand = e.command !== undefined
    const words = requestWords(boundedHead(e.text), isCommand)
    const { ask } = await read($, journal)
    await apply($, { kind: 'prompted', goal: firstSentence(words, SENTENCE_LIMIT), request: safeLine(words, REQUEST_LIMIT), isCommand })
    if ((await read($, journal)).ask !== ask) await labelMilestone($, '')
    return next(e)
  })

  on('turn.start', async ($, e, next) => {
    if (e.agentId === undefined) await apply($, { kind: 'turnStarted' })
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    const isAnswered = e.reason === 'answer'
    if (e.agentId !== undefined) {
      await apply($, { kind: 'helperEnded', helperId: e.agentId, outcome: isAnswered ? 'passed' : 'stopped' })
      return next(e)
    }
    const question = isAnswered ? closingQuestion(e.answer, SENTENCE_LIMIT) : ''
    await apply($, { kind: 'turnEnded', isAnswered, answer: firstSentence(e.answer, SENTENCE_LIMIT), question })
    return next(e)
  })

  on('classic.Stop', async ($, e, next) => {
    for (const task of e.background_tasks ?? []) {
      const name = safeLine(task.description, HELPER_NAME_LIMIT)
      if (name) await apply($, { kind: 'helperNamed', helperId: task.id, name })
    }
    return next(e)
  })

  on('session.state', async ($, e, next) => {
    const waitingFor = e.status === 'waiting' ? (WAITING_WORDS[e.waitingFor ?? ''] ?? WAITING_FOR_ANYTHING) : ''
    await apply($, { kind: 'waited', on: waitingFor })
    return next(e)
  })

  on('session.append', { door: 'response' }, async ($, e, next) => {
    const said = e.agentId === undefined ? e.message.content.map(block => (block.type === 'text' ? block.text : '')).join('\n') : ''
    const event = { kind: 'said', intention: intention(said, SENTENCE_LIMIT), learned: finding(said, LEARNED_LIMIT) } as const
    if (event.intention || event.learned) await apply($, event)
    return next(e)
  })

  on('agent.spawn', async ($, e, next) => {
    const spawned = await next(e)
    if (spawned.agentId) {
      const name = safeLine(e.description, HELPER_NAME_LIMIT)
      await apply($, { kind: 'helperStarted', helperId: spawned.agentId, callId: e.tool_use_id, parentId: e.parentAgentId ?? '', name })
    }
    return spawned
  })

  on('tool.call', async ($, e, next) => {
    const call = e as unknown as ToolCall
    const question = questionOf(call)
    if (question) {
      await apply($, { kind: 'asked', question })
      return next(e).finally(() => apply($, { kind: 'answered' }))
    }
    if (!isDrawn(call)) {
      const answer = await next(e)
      const change = planChange(call, answer as ToolAnswer)
      if (change) await changePlan($, change)
      return answer
    }
    const helperId = helperOf(call)
    if (helperId) {
      await apply($, { kind: 'helperCalled', helperId })
      return next(e)
    }
    const id = e.tool_use_id
    await apply($, { kind: 'actionStarted', id, shape: kindAtStart(call), label: labelOf(call), doing: doingOf(call), place: placeOf(call), attempt: attemptOf(call) })
    const answer = await next(e).catch(async (error: unknown) => {
      await apply($, { kind: 'actionEnded', id, shape: kindAtStart(call), outcome: 'stopped', helperId: '' })
      throw error
    })
    const said = answer as ToolAnswer
    await apply($, { kind: 'actionEnded', id, shape: kindAtEnd(call, said), outcome: outcomeOf(said), helperId: helperStarted(said) })
    pace = queued(pace, id)
    labelInBackground($)
    return answer
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const current = await read($, journal)
    if (e.props.hasSurvey || !hasContent(current, e.props.isWorking)) return next(e)
    const { Box, Button, Text } = $.ui.resolve(e)
    const Svg = e.surface === 'desktop' ? $.ui.resolve(e).Svg : null
    const scene = { journal: current, drill: await read($, drill), isWorking: e.props.isWorking, columns: e.props.bodyColumns, press: pressing($) }
    const below = await next(e)
    return (
      <Box flexDirection="column">
        {drawMap({ Box, Button, Text, Svg }, scene)}
        {below}
      </Box>
    )
  })

  on('ui.render', { component: 'AbovePromptList' }, async ($, e, next) => {
    const { rows, isWorking, hasSurvey } = e.props
    const isDrawnHere = !hasSurvey && rows.some(row => row.plugin === OWN_ROW)
    const isPanelOpen = !isClosed(await read($, drill))
    if (!isDrawnHere || !isMapOpen(await read($, journal), isPanelOpen, isWorking)) return next(e)
    return next({ ...e, props: { ...e.props, rows: rows.filter(row => row.plugin !== SIBLING_ROW) } })
  })
}
