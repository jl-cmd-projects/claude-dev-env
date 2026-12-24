import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import { EMPTY, FINISHED, LEFT, carried, hiddenAgain, isAllDone, isFromPerson, questionAsked, reduce, standing, verdictFrom, view, waitingOn, waitsIn } from './strip'
import type { Event, ToolCall } from './strip'
import { planChange } from './calls.ts'
import { failingNow, forget, heldUpBy, holdPrompt, note, noteCall, noteEnding, noteHelpers, noteTurn, noteWords, plannedSteps, restorePlan } from './recording.ts'
import { closingRead, redact } from './redact.ts'

const state = atom({ plugin: 'session-strip', key: 'state' } as const, EMPTY, { shape: 'state-2' })
const before = atom({ plugin: 'session-strip', key: 'state' } as const, EMPTY, { shape: 'state-1' })
const canArchive = atom({ plugin: 'session-strip', key: 'canArchive' } as const, false)
const notice = atom({ plugin: 'session-strip', key: 'notice' } as const, '')

const ARCHIVE_TOOL = 'mcp__ccd_session_mgmt__archive_session'

const apply = ($: EngineInterface, event: Event) => update($, state, current => reduce(current, event))

async function readRecord($: EngineInterface, isPlanChanged: boolean): Promise<void> {
  if (isPlanChanged) await apply($, { kind: 'listed', items: await plannedSteps($) })
  await apply($, { kind: 'failing', stuckOn: await failingNow($) })
}

let followed: Promise<void> = Promise.resolve()

function follow($: EngineInterface, isPlanChanged: boolean): Promise<void> {
  followed = followed.catch(() => undefined).then(() => readRecord($, isPlanChanged))
  return followed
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
    await follow($, planChange(call, ran) !== null)
    return ran
  })

  on('prompt.submit', async ($, e, next) => {
    if (isFromPerson((e as { origin?: { kind?: string } }).origin?.kind)) await apply($, { kind: 'replied' })
    return holdPrompt(e, () => next(e))
  })

  on('turn.start', async ($, e, next) => {
    if (e.agentId === undefined) {
      await apply($, { kind: 'started' })
      await noteTurn($, e.text)
      await update($, notice, () => '')
    }
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    await noteEnding($, e)
    if (e.agentId === undefined) {
      const turn = ++turns
      await apply($, { kind: 'finished', answer: e.answer, reason: e.reason })
      if (standing({ ...(await read($, state)), waitingFor: '' }, false) === 'checking') void judge($, e.answer, () => turn === turns).catch(() => undefined)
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

  on('session.state', async ($, e, next) => {
    await apply($, { kind: 'heldUp', waitingFor: await heldUpBy($, e.waitingFor) })
    return next(e)
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (e.props.hasSurvey) return next(e)
    const { Box, Button, Text } = $.ui.resolve(e)
    const current = await read($, state)
    const isArchivable = standing(current, e.props.isWorking) === 'done' && (await read($, canArchive))
    const told = redact(await read($, notice))
    const lines = view(current, e.props.isWorking, e.props.maxRows - (isArchivable ? 1 : 0) - (told ? 1 : 0))
    const below = await next(e)

    return (
      <Box flexDirection="column">
        {lines.map(line => (
          <Text bold={line.tone === 'headline'} dimColor={line.tone === 'step'}>
            {line.text}
          </Text>
        ))}
        {isArchivable && <Button key="archive" label="Archive" onPress={() => archive($)} />}
        {told && <Text color="warning">{told}</Text>}
        {below}
      </Box>
    )
  })
}
