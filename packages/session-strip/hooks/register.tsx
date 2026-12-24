import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import { SENTENCE_LIMIT, attemptOf, backgroundOf, helperOf, helperStarted, isDrawn, kindAtEnd, kindAtStart, labelOf, outcomeOf, placeOf, planChange } from './calls.ts'
import type { PlanChange, ToolAnswer } from './calls.ts'
import { closeButton, drawRoute } from './draw.tsx'
import { CLOSED } from './drill.ts'
import { LEARNED_LIMIT, record, rehidden } from './journal.ts'
import type { JournalEvent } from './journal.ts'
import { labelRequest, labelsFrom } from './labels.ts'
import { FRESH_PACE, queued, waitBeforeLabel } from './pace.ts'
import { closingQuestion, finding, firstSentence, intention, requestWords } from './plain.ts'
import type { Press } from './scene.ts'
import { EMPTY_JOURNAL } from './steps.ts'
import { safeLine } from './text.ts'
import { hasRoute } from './view.ts'
import { EMPTY, FINISHED, LEFT, carried, hiddenAgain, isFromPerson, isRefused, questionAsked, reduce, standing, taskEvent, verdictFrom, view, safeDescription, waitingOn, waitsIn } from './strip'
import type { Event, ToolCall } from './strip'
import { boundedHead, closingRead, redact } from './redact.ts'
import type { Drill } from '../types'

const state = atom({ plugin: 'session-strip', key: 'state' } as const, EMPTY, { shape: 'state-2' })
const before = atom({ plugin: 'session-strip', key: 'state' } as const, EMPTY, { shape: 'state-1' })
const canArchive = atom({ plugin: 'session-strip', key: 'canArchive' } as const, false)
const notice = atom({ plugin: 'session-strip', key: 'notice' } as const, '')

const journal = atom({ plugin: 'session-strip', key: 'journal' } as const, EMPTY_JOURNAL, { shape: 'journal-1' })
const drill = atom({ plugin: 'session-strip', key: 'drill' } as const, CLOSED, { shape: 'drill-1' })

const CURRENT_INK: Record<string, string> = { '▶': 'suggestion', '◔': 'warning', '?': 'warning' }
const ARCHIVE_TOOL = 'mcp__ccd_session_mgmt__archive_session'
const REQUEST_LIMIT = 500
const HELPER_NAME_LIMIT = 90

const note = ($: EngineInterface, event: JournalEvent) => update($, journal, current => record(current, event))
const pressing = ($: EngineInterface): Press => (next: (current: Drill) => Drill) => () => update($, drill, next)

let pace = FRESH_PACE
let sessionsEnded = 0

const logFault = ($: EngineInterface) => (error: unknown): null => {
  $.ui.log(`background: ${error instanceof Error ? error.name : typeof error}`, { to: 'debug' })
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
  if (labels) await note($, labels)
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
  const now = await $.clock.now().catch(logFault($))
  if (now === null) return
  pace = { ...pace, milestoneAt: now, finishedStepId }
  labelInBackground($)
}

async function changePlan($: EngineInterface, change: PlanChange): Promise<void> {
  const earlier = new Map((await read($, journal)).steps.map(step => [step.id, step]))
  await note($, change)
  const after = await read($, journal)
  const finished = after.steps.findLast(step => step.status === 'completed' && earlier.get(step.id)?.status !== 'completed')
  const isReworded = after.steps.some(step => step.title !== '' && step.title !== earlier.get(step.id)?.title)
  if (finished || isReworded) await labelMilestone($, finished?.id ?? pace.finishedStepId)
}

async function seedRecord($: EngineInterface): Promise<void> {
  if ((await read($, journal)).steps.length > 0) return
  for (const step of (await read($, state)).steps) {
    await note($, { kind: 'taskAdded', id: step.id, title: step.content })
    await note($, { kind: 'taskChanged', id: step.id, title: '', status: step.status })
  }
}

async function follow($: EngineInterface, call: ToolCall & { tool_use_id?: string }, next: () => Promise<ToolAnswer>): Promise<ToolAnswer> {
  if (!isDrawn(call)) {
    const answer = await next()
    const change = isRefused(answer) ? null : planChange(call, answer)
    if (change) await changePlan($, change)
    return answer
  }
  const helperId = helperOf(call)
  if (helperId) {
    await note($, { kind: 'helperCalled', helperId })
    return next()
  }
  const id = call.tool_use_id ?? ''
  await note($, { kind: 'actionStarted', id, shape: kindAtStart(call), label: labelOf(call), place: placeOf(call), attempt: attemptOf(call) })
  const answer = await next().catch(async (error: unknown) => {
    await note($, { kind: 'actionEnded', id, shape: kindAtStart(call), outcome: 'stopped', helperId: '' })
    throw error
  })
  await note($, { kind: 'actionEnded', id, shape: kindAtEnd(call, answer), outcome: outcomeOf(answer), helperId: helperStarted(answer), task: backgroundOf(answer) })
  pace = queued(pace, id)
  labelInBackground($)
  return answer
}

const apply = ($: EngineInterface, event: Event) => update($, state, current => reduce(current, event))

async function judge($: EngineInterface, answer: string, isCurrent: () => boolean): Promise<void> {
  const { said, isMissingWords } = closingRead(answer)
  const label = said.trim() ? await $.model.classify(said, [FINISHED, LEFT]).catch(() => undefined) : undefined
  if (!isCurrent()) return
  const outcome = isMissingWords && label === FINISHED ? 'unknown' : verdictFrom(label)
  if (outcome === 'done') {
    const tools = await $.tool.list().catch(() => [])
    await update($, canArchive, () => tools.some(tool => tool.name === ARCHIVE_TOOL))
  }
  const unfinished = outcome === 'done' ? (await read($, state)).steps.filter(step => step.content && step.status !== 'completed').length : 0
  if (!isCurrent()) return
  await apply($, { kind: 'judged', outcome })
  if (unfinished > 0) await note($, { kind: 'moved', isAdvance: true, done: [], start: 0 })
}

async function archive($: EngineInterface): Promise<void> {
  await update($, notice, () => '')
  const said = await $.tool
    .call({ tool: ARCHIVE_TOOL, session_id: 'self', reason: 'The person pressed Archive on the strip' } as never)
    .then(
      ran => (ran.deny ? `Not archived: ${ran.deny}` : (ran.text ?? '')),
      (error: Error) => `Not archived: ${error.message}`,
    )
  if (said) await update($, notice, () => redact(said))
}

export const register: Register = on => {
  let turns = 0

  on('session.start', async ($, e, next) => {
    const old = carried(await read($, before))
    if (old) await update($, state, () => old)
    await update($, state, hiddenAgain)
    await update($, notice, redact)
    await apply($, { kind: 'judged', outcome: 'unknown' })
    await update($, journal, rehidden)
    await seedRecord($)
    return next(e)
  })

  on('session.end', async ($, e, next) => {
    await update($, journal, () => EMPTY_JOURNAL)
    await update($, drill, () => CLOSED)
    pace = FRESH_PACE
    sessionsEnded += 1
    return next(e)
  })

  on('session.append', { door: 'response' }, async ($, e, next) => {
    const said = e.agentId === undefined ? e.message.content.map(block => (block.type === 'text' ? block.text : '')).join('\n') : ''
    const event = { kind: 'said', intention: intention(said, SENTENCE_LIMIT), learned: finding(said, LEARNED_LIMIT) } as const
    if (event.intention || event.learned) await note($, event)
    return next(e)
  })

  on('agent.spawn', async ($, e, next) => {
    const spawned = await next(e)
    if (spawned.agentId) {
      const name = safeLine(safeDescription(e.description, ''), HELPER_NAME_LIMIT)
      await note($, { kind: 'helperStarted', helperId: spawned.agentId, callId: e.tool_use_id, parentId: e.parentAgentId ?? '', name })
    }
    return spawned
  })

  on('tool.call', async ($, e, next) => {
    const call = e as unknown as ToolCall
    const question = questionAsked(call)
    if (question) {
      await apply($, { kind: 'asked', question })
      const answered = await next(e)
      await apply($, { kind: 'answered' })
      return answered
    }
    const ran = (await follow($, call, () => next(e) as Promise<ToolAnswer>)) as Awaited<ReturnType<typeof next>>
    const event = isRefused(ran) ? null : taskEvent(call, ran.result)
    if (event) await apply($, event)
    return ran
  })

  on('prompt.submit', async ($, e, next) => {
    if (!isFromPerson((e as { origin?: { kind?: string } }).origin?.kind)) return next(e)
    await apply($, { kind: 'replied' })
    if (e.isMeta) return next(e)
    const isCommand = e.command !== undefined
    const words = requestWords(boundedHead(e.text), isCommand)
    const { ask } = await read($, journal)
    await note($, { kind: 'prompted', goal: firstSentence(words, SENTENCE_LIMIT), request: safeLine(words, REQUEST_LIMIT), isCommand })
    if ((await read($, journal)).ask !== ask) await labelMilestone($, '')
    return next(e)
  })

  on('turn.start', async ($, e, next) => {
    if (e.agentId === undefined) {
      await apply($, { kind: 'started' })
      await update($, notice, () => '')
      await note($, { kind: 'turnStarted' })
    }
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    const isAnswered = e.reason === 'answer'
    if (e.agentId !== undefined) await note($, { kind: 'helperEnded', helperId: e.agentId, outcome: isAnswered ? 'passed' : 'stopped' })
    else {
      await note($, { kind: 'turnEnded', isAnswered, question: isAnswered ? closingQuestion(e.answer, SENTENCE_LIMIT) : '' })
      const turn = ++turns
      await apply($, { kind: 'finished', answer: e.answer, reason: e.reason })
      if (standing(await read($, state), false) === 'checking') void judge($, e.answer, () => turn === turns).catch(logFault($))
    }
    return next(e)
  })

  on('classic.Stop', async ($, e, next) => {
    await apply($, { kind: 'waiting', count: waitsIn(e), on: waitingOn(e) })
    await note($, { kind: 'background', background: (e.background_tasks ?? []).map(task => task.id) })
    for (const task of e.background_tasks ?? []) {
      const name = safeLine(safeDescription(task.description, (task as { command?: unknown }).command), HELPER_NAME_LIMIT)
      if (name) await note($, { kind: 'helperNamed', helperId: task.id, name })
    }
    return next(e)
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (e.props.hasSurvey) return next(e)
    const { Box, Button, Text } = $.ui.resolve(e)
    const current = await read($, state)
    const isArchivable = standing(current, e.props.isWorking) === 'done' && (await read($, canArchive))
    const told = redact(await read($, notice))
    const [head, ...asks] = view(current, e.props.isWorking, e.props.maxRows - (isArchivable ? 1 : 0) - (told ? 1 : 0))
    const record = await read($, journal)
    const Svg = e.surface === 'desktop' ? $.ui.resolve(e).Svg : null
    const table = { Box, Button, Text, Svg }
    const stands = standing(current, e.props.isWorking)
    const scene = { journal: record, drill: await read($, drill), isWorking: e.props.isWorking, asks: current.ask !== '', waits: stands === 'waiting', columns: e.props.bodyColumns, press: pressing($) }
    const below = await next(e)

    return (
      <Box flexDirection="column">
        <Box gap={1}>
          <Text bold>{head!.text}</Text>
          {closeButton(table, scene)}
        </Box>
        {asks.map(line =>
          line.tone === 'current' ? (
            <Text>
              <Text color={CURRENT_INK[line.text.slice(0, 1)] ?? 'inactive'}>{line.text.slice(0, 1)}</Text>
              {line.text.slice(1)}
            </Text>
          ) : (
            <Text>{line.text}</Text>
          ),
        )}
        {hasRoute(record, e.props.isWorking) && drawRoute(table, scene)}
        {isArchivable && <Button key="archive" label="Archive" onPress={() => archive($)} />}
        {told && <Text color="warning">{told}</Text>}
        {below}
      </Box>
    )
  })
}
