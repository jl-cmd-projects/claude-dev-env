import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import { EMPTY, FEWEST_ROWS, FINISHED, LEFT, asksBack, carried, hiddenAgain, isAllDone, isFromPerson, isRefused, questionAsked, reduce, standing, verdictFrom, view, waitingOn, waitsIn, withoutStopped } from './strip'
import type { Event, ToolCall, Work } from './strip'
import type { Drill } from '../types'
import { moveIdOf, movesRow, openMove, rowsOf } from './draw.tsx'
import type { Table } from './draw.tsx'
import { planChange } from './calls.ts'
import type { PlanChange } from './calls.ts'
import { CLOSED, drillFrom, pressNeeds, pressStuck } from './drill.ts'
import { stuckOn } from './journal.ts'
import { failingNow, forget, hasSetAside, heldUpBy, holdPrompt, isUnknownTask, note, noteCall, noteEnding, noteHelpers, noteRequest, noteReturn, noteRun, noteSpawn, noteTurn, noteWaiting, noteWords, plannedSteps, recorded, restorePlan } from './recording.ts'
import { closingRead, redact } from './redact.ts'
import { afterCall, askedToReport, heard, isFromSession, withSessions } from './sessions.ts'
import type { OtherSession } from '../types'
import { rowsTaken } from './text.ts'
import { doingOf, hasWork, isMidTurn } from './view.ts'

const state = atom({ plugin: 'session-strip', key: 'state' } as const, EMPTY, { shape: 'state-2' })
const before = atom({ plugin: 'session-strip', key: 'state' } as const, EMPTY, { shape: 'state-1' })
const canArchive = atom({ plugin: 'session-strip', key: 'canArchive' } as const, false)
const notice = atom({ plugin: 'session-strip', key: 'notice' } as const, '')
const drill = atom({ plugin: 'session-strip', key: 'drill' } as const, CLOSED)
const sessions = atom({ plugin: 'session-strip', key: 'sessions' } as const, [] as readonly OtherSession[], { shape: 'sessions-1' })

const ARCHIVE_TOOL = 'mcp__ccd_session_mgmt__archive_session'

const track = ($: EngineInterface, change: (held: readonly OtherSession[]) => readonly OtherSession[]) => update($, sessions, change, { lasts: 'transcript' })

const apply = ($: EngineInterface, event: Event) => update($, state, current => reduce(current, event))
const count = ($: EngineInterface) => apply($, { kind: 'waiting', count: waitsIn(work), on: waitingOn(work) })

let applied: Promise<unknown> = Promise.resolve()

function inTurn(work: () => Promise<unknown>): Promise<unknown> {
  applied = applied.catch(() => undefined).then(work)
  return applied
}

const relist = ($: EngineInterface) => inTurn(async () => apply($, { kind: 'listed', items: await plannedSteps($) }))
const rehold = ($: EngineInterface) => inTurn(() => apply($, { kind: 'heldUp', waitingFor: heldUpBy() }))
const recheck = ($: EngineInterface) => inTurn(async () => apply($, { kind: 'failing', stuckOn: await failingNow($) }))

let turns = 0
let closing = ''
let work: Work = {}
let beforeClear: readonly OtherSession[] = []
let changes = 0
let isInterrupted = false
let reading: Promise<void> = Promise.resolve()

async function follow($: EngineInterface, change: PlanChange, seen: number): Promise<void> {
  const isStale = change.kind === 'tasksFound' && seen !== changes
  if (change.kind !== 'tasksFound') changes += 1
  if (isStale || (await isUnknownTask($, change))) reading = findTasks($)
  if (isStale) return
  await note($, change)
  await relist($)
}

async function findTasks($: EngineInterface): Promise<void> {
  const seen = changes
  const call = { tool: 'TaskList' } as const
  const ran = await $.tool.call(call).catch(() => null)
  const found = ran && planChange(call, ran)
  if (seen !== changes) return findTasks($)
  if (!found) return
  await note($, found)
  await relist($)
}

async function judge($: EngineInterface, answer: string, isCurrent: () => boolean): Promise<void> {
  const { said, isMissingWords } = closingRead(answer)
  const label = said.trim() ? await $.model.classify(said, [FINISHED, LEFT]).catch(() => undefined) : undefined
  await reading
  if (!isCurrent()) return
  const verdict = isMissingWords && label === FINISHED ? 'unknown' : verdictFrom(label)
  const outcome = verdict === 'done' && (await hasSetAside($)) ? 'none' : verdict
  if (outcome === 'done') {
    const tools = await $.tool.list().catch(() => [])
    await update($, canArchive, () => tools.some(tool => tool.name === ARCHIVE_TOOL))
  }
  if (isCurrent() && isAllDone(await apply($, { kind: 'judged', outcome }))) await note($, { kind: 'moved', isAdvance: true, done: [], start: 0 })
}

async function check($: EngineInterface): Promise<void> {
  const turn = turns
  const isChecking = async () => turn === turns && standing({ ...(await read($, state)), waitingFor: '' }, false) === 'checking'
  const settle = () => judge($, closing, () => turn === turns)
  if (await isChecking()) void settle().catch(() => undefined)
  else void reading.then(isChecking).then(isLate => isLate && settle()).catch(() => undefined)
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
  on('session.start', async ($, e, next) => {
    const old = carried(await read($, before))
    if (old) await update($, state, () => old)
    await update($, state, hiddenAgain)
    await update($, notice, redact)
    await apply($, { kind: 'judged', outcome: 'unknown' })
    const { steps } = await read($, state)
    const isRecorded = (await plannedSteps($)).length > 0
    reading = findTasks($)
    if (!isRecorded) reading = reading.then(() => restorePlan($, steps))
    reading = reading.then(() => relist($)).then(() => undefined)
    return next(e)
  })

  on('session.load', async ($, e, next) => {
    const loaded = await next(e)
    reading = findTasks($)
    return loaded
  })

  on('session.end', async ($, e, next) => {
    if (e.reason !== 'unload') {
      beforeClear = await read($, sessions)
      await forget($)
    }
    return next(e)
  })

  on('tool.call', async ($, e, next) => {
    const call = e as unknown as ToolCall
    const finish = () => noteCall($, call, () => next(e)).finally(() => (noteReturn(call) ? rehold($) : undefined))
    const question = questionAsked(call)
    if (question) {
      await apply($, { kind: 'asked', question })
      const answered = await finish()
      await apply($, { kind: 'answered' })
      return answered
    }
    const seen = changes
    const ran = await finish()
    if (!isRefused(ran)) await track($, held => afterCall(held, call, ran.text ?? ''))
    const change = planChange(call, ran)
    if (change) await follow($, change, seen)
    await recheck($)
    return ran
  })

  on('tool.run', async ($, e, next) => {
    if (noteRun(e as unknown as ToolCall)) await rehold($)
    return next(e)
  })

  on('prompt.submit', async ($, e, next) => {
    if (isFromPerson((e as { origin?: { kind?: string } }).origin?.kind) && !isFromSession(e.text)) {
      await Promise.all([asksBack(e.text) ? undefined : apply($, { kind: 'replied' }), track($, held => askedToReport(held, e.text))])
    } else await track($, held => heard(held, e.text))
    return holdPrompt($, e, () => next(e))
  })

  on('turn.start', async ($, e, next) => {
    if (e.agentId === undefined) {
      isInterrupted = false
      await apply($, { kind: 'started' })
      const { ask } = await recorded($)
      await noteTurn($, e.text)
      if ((await recorded($)).ask !== ask) await update($, drill, () => CLOSED)
      else await update($, drill, saved => (saved.isAskOpen ? { ...drillFrom(saved), isAskOpen: false } : saved))
      await relist($)
      await update($, notice, () => '')
    }
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    const isStopped = e.agentId === undefined && isInterrupted
    const reason = isStopped ? 'aborted' : e.reason
    await noteEnding($, { ...e, reason })
    if (e.agentId === undefined) {
      turns += 1
      closing = e.answer
      if (reason !== 'answer') work = {}
      await relist($)
      await apply($, { kind: 'finished', answer: e.answer, reason })
      await check($)
    }
    return next(e)
  })

  on('classic.Interrupt', async (_, e, next) => {
    isInterrupted = true
    return next(e)
  })

  on('classic.Stop', async ($, e, next) => {
    work = { ...e, background_tasks: withSessions(e.background_tasks ?? [], await read($, sessions)) }
    await count($)
    await noteHelpers($, e.background_tasks)
    return next(e)
  })

  on('session.append', async ($, e, next) => {
    const left = withoutStopped(work, e)
    if (left !== work) {
      work = left
      await count($)
      await check($)
    }
    return next(e)
  })

  on('classic.SessionStart', async ($, e, next) => {
    if (e.source === 'clear') await track($, () => beforeClear)
    if (e.source !== 'compact') {
      work = { background_tasks: withSessions(work.background_tasks ?? [], await read($, sessions)) }
      await count($)
    }
    return next(e)
  })

  on('agent.spawn', async ($, e, next) => {
    const spawned = await next(e)
    await noteSpawn($, e, spawned.agentId)
    return spawned
  })

  on('session.append', { door: 'response' }, async ($, e, next) => {
    if (e.agentId === undefined) await noteWords($, e)
    return next(e)
  })

  on('session.state', async ($, e, next) => {
    noteWaiting(e.waitingFor)
    await rehold($)
    return next(e)
  })

  on('classic.PermissionRequest', async ($, e, next) => {
    const home = (await $.env.get('USERPROFILE')) ?? (await $.env.get('HOME')) ?? ''
    noteRequest({ ...(e.tool_input as Record<string, unknown>), tool: e.tool_name, agentId: e.agent_id }, { working: e.cwd, home })
    await rehold($)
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
    const journal = await recorded($)
    const room = e.props.maxRows - [isArchivable, told].filter(Boolean).length
    const hasRoom = room > Math.min(FEWEST_ROWS, view(current, e.props.isWorking, room).length)
    const doing = stands === 'working' && hasRoom && isMidTurn(journal) ? doingOf(journal) : ''
    const [status, ...lines] = view(current, e.props.isWorking, doing ? room - 1 : room)
    const question = lines.find(line => line.tone === 'ask')
    const scene = {
      journal,
      drill: drillFrom(await read($, drill)),
      isWorking: e.props.isWorking || current.steps.some(step => step.status === 'in_progress'),
      isDone: stands === 'done',
      columns: e.props.bodyColumns,
      isTerminal: e.surface === 'terminal',
      press: (change: (current: Drill) => Drill) => () => update($, drill, saved => change(drillFrom(saved))),
    }
    const wholeAsk = stands === 'needs' && scene.drill.isAskOpen ? redact(journal.question || current.ask || current.waitingFor || '') : ''
    const askLine = wholeAsk ? `→ ${wholeAsk}` : (question?.text ?? '')
    const failing = stands === 'stuck' ? stuckOn(journal) : null
    const failingMove = failing ? moveIdOf(scene, failing.id) : ''
    const headline =
      stands === 'needs' && status ? (
        <Button key="needs" plain label={status.text} onPress={scene.press(pressNeeds)}>
          <Text bold>{status.text}</Text>
        </Button>
      ) : stands === 'stuck' && status && failing && failingMove ? (
        <Button key="stuck" plain label={status.text} onPress={scene.press(pressStuck(failingMove, failing.id))}>
          <Text bold>{status.text}</Text>
        </Button>
      ) : (
        <Text bold>{status?.text}</Text>
      )
    const shownLines = [status, ...lines].map(line => (line === question ? { ...line, text: askLine } : line))
    const rowsHeld = shownLines.reduce((sum, line) => sum + rowsTaken(line?.text ?? '', e.props.bodyColumns), doing ? 1 : 0)
    const free = room - rowsHeld
    const hasMoves = hasWork(journal) && (isMidTurn(journal) || !e.props.isWorking) && rowsOf(scene) <= free
    const opening = { ...scene, openRows: free - rowsOf(scene) }
    const below = await next(e)

    return (
      <Box flexDirection="column">
        {headline}
        {doing && <Text wrap="truncate-end">{doing}</Text>}
        {askLine && <Text wrap={wholeAsk ? 'wrap' : undefined}>{askLine}</Text>}
        {hasMoves && movesRow(table, opening)}
        {lines.filter(line => line !== question).map(line => (
          <Text dimColor={line.tone === 'step'}>{line.text}</Text>
        ))}
        {hasMoves && openMove(table, opening)}
        {isArchivable && <Button key="archive" label="Archive" onPress={() => archive($)} />}
        {told && <Text color="warning">{told}</Text>}
        {below}
      </Box>
    )
  })
}
