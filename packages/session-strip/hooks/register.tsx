import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import { EMPTY, FINISHED, LEFT, carried, hiddenAgain, isAllDone, isFromPerson, questionAsked, reduce, standing, unwrapped, verdictFrom, view, waitingOn, waitsIn } from './strip'
import type { Event, ToolCall } from './strip'
import type { Drill } from '../types'
import { movesRow, openMove, rowsOf } from './draw.tsx'
import type { Table } from './draw.tsx'
import { planChange } from './calls.ts'
import { CLOSED, drillFrom } from './drill.ts'
import { forget, holdPrompt, note, noteCall, noteEnding, noteHelpers, noteTurn, noteWords, plannedSteps, recorded, restorePlan } from './recording.ts'
import { closingRead, redact } from './redact.ts'
import { doingOf, hasWork } from './view.ts'

const state = atom({ plugin: 'session-strip', key: 'state' } as const, EMPTY, { shape: 'state-2' })
const before = atom({ plugin: 'session-strip', key: 'state' } as const, EMPTY, { shape: 'state-1' })
const canArchive = atom({ plugin: 'session-strip', key: 'canArchive' } as const, false)
const notice = atom({ plugin: 'session-strip', key: 'notice' } as const, '')
const drill = atom({ plugin: 'session-strip', key: 'drill' } as const, CLOSED)

const ARCHIVE_TOOL = 'mcp__ccd_session_mgmt__archive_session'

const apply = ($: EngineInterface, event: Event) => update($, state, current => reduce(current, event))

let relisted: Promise<unknown> = Promise.resolve()

function relist($: EngineInterface): Promise<unknown> {
  relisted = relisted.catch(() => undefined).then(async () => apply($, { kind: 'listed', items: await plannedSteps($) }))
  return relisted
}

async function judge($: EngineInterface, answer: string, isCurrent: () => boolean): Promise<void> {
  const { said, isMissingWords } = closingRead(answer)
  const label = said.trim() ? await $.model.classify(said, [FINISHED, LEFT]).catch(() => undefined) : undefined
  if (!isCurrent()) return
  const outcome = isMissingWords && label === FINISHED ? 'unknown' : verdictFrom(label)
  if (outcome === 'done') {
    const tools = await $.tool.list().catch(() => [])
    await update($, canArchive, () => tools.some(tool => tool.name === ARCHIVE_TOOL))
  }
  if (isCurrent() && isAllDone(await apply($, { kind: 'judged', outcome }))) await note($, { kind: 'moved', isAdvance: true, done: [], start: 0 })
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
    await restorePlan($, (await read($, state)).steps)
    await update($, notice, redact)
    await apply($, { kind: 'judged', outcome: 'unknown' })
    return next(e)
  })

  on('session.end', async ($, e, next) => {
    if (e.reason !== 'unload') await forget($)
    return next(e)
  })

  on('tool.call', async ($, e, next) => {
    const call = e as unknown as ToolCall
    const question = questionAsked(call)
    if (question) {
      await apply($, { kind: 'asked', question })
      const answered = await noteCall($, call, () => next(e))
      await apply($, { kind: 'answered' })
      return answered
    }
    const ran = await noteCall($, call, () => next(e))
    if (planChange(call, ran)) await relist($)
    return ran
  })

  on('prompt.submit', async ($, e, next) => {
    if (isFromPerson((e as { origin?: { kind?: string } }).origin?.kind)) await apply($, { kind: 'replied' })
    return holdPrompt(e, () => next(e))
  })

  on('turn.start', async ($, e, next) => {
    if (e.agentId === undefined) {
      await apply($, { kind: 'started' })
      const { ask } = await recorded($)
      await noteTurn($, e.text)
      if ((await recorded($)).ask !== ask) await update($, drill, () => CLOSED)
      await update($, notice, () => '')
    }
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    await noteEnding($, e)
    if (e.agentId === undefined) {
      const turn = ++turns
      await apply($, { kind: 'finished', answer: e.answer, reason: e.reason })
      if (standing(await read($, state), false) === 'checking') void judge($, e.answer, () => turn === turns).catch(() => undefined)
    }
    return next(e)
  })

  on('classic.Stop', async ($, e, next) => {
    await apply($, { kind: 'waiting', count: waitsIn(e), on: waitingOn(e) })
    await noteHelpers($, e.background_tasks)
    return next(e)
  })

  on('session.append', { door: 'response' }, async ($, e, next) => {
    if (e.agentId === undefined) await noteWords($, e)
    return next(e)
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (e.props.hasSurvey) return next(e)
    const table = $.ui.resolve(e) as Table
    const { Box, Button, Text } = table
    const current = await read($, state)
    const stands = standing(current, e.props.isWorking)
    const isArchivable = stands === 'done' && (await read($, canArchive))
    const told = redact(await read($, notice))
    const work = await recorded($)
    const doing = stands === 'working' && hasWork(work) ? unwrapped(doingOf(work)) : ''
    const scene = {
      journal: work,
      drill: drillFrom(await read($, drill)),
      isWorking: e.props.isWorking,
      isDone: stands === 'done',
      columns: e.props.bodyColumns,
      isTerminal: e.surface === 'terminal',
      press: (change: (current: Drill) => Drill) => () => update($, drill, saved => change(drillFrom(saved))),
    }
    const [status, question] = view(current, e.props.isWorking)
    const otherRows = [status, question, doing, isArchivable, told].filter(Boolean).length
    const isMovesShown = hasWork(work) && rowsOf(scene) + otherRows <= e.props.maxRows
    const below = await next(e)

    return (
      <Box flexDirection="column">
        <Text bold>{status?.text}</Text>
        {doing && <Text wrap="truncate-end">{doing}</Text>}
        {question && <Text>{question.text}</Text>}
        {isMovesShown && movesRow(table, scene)}
        {isMovesShown && openMove(table, scene)}
        {isArchivable && <Button key="archive" label="Archive" onPress={() => archive($)} />}
        {told && <Text color="warning">{told}</Text>}
        {below}
      </Box>
    )
  })
}
