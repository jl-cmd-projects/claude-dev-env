import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import { EMPTY, FINISHED, LEFT, asksBack, bottomAction, carried, hiddenAgain, isAllDone, isFromPerson, isRefused, questionAsked, reduce, rowsWanted, standing, verdictFrom, view, waitingItems, waitingOn, waitsIn, withoutStopped } from './strip'
import type { BottomAction, Event, Line, ToolCall, Work } from './strip'
import type { Drill } from '../types'
import { hasOpenMove, isDoingInMoves, moveOf, movesRow, openMove, rowsOf, statusPanel } from './draw.tsx'
import type { Scene, Table } from './draw.tsx'
import { finishedMoves, movesOf } from './moves.ts'
import { planChange } from './calls.ts'
import type { PlanChange } from './calls.ts'
import { CLOSED, ROWS_PER_PAGE, drillFrom, pressHalted, pressNeeds, pressStuck, pressWaiting } from './drill.ts'
import { stuckOn } from './journal.ts'
import { failingNow, forget, hasSetAside, heldUpBy, holdPrompt, isUnknownTask, note, noteCall, noteEnding, noteHelpers, noteRequest, noteReturn, noteRun, noteSpawn, noteTurn, noteWaiting, noteWords, plannedSteps, recorded, restorePlan } from './recording.ts'
import { closingRead, redact } from './redact.ts'
import { afterCall, askedToReport, heard, isFromSession, withSessions } from './sessions.ts'
import type { OtherSession } from '../types'
import { WORKING, doingOf, hasWork, isMidTurn } from './view.ts'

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
let sessionEpoch = 0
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

async function recordNotice($: EngineInterface, said: string): Promise<void> {
  if (said) await update($, notice, () => redact(said))
}

async function archive($: EngineInterface): Promise<void> {
  await update($, notice, () => '')
  const said = await $.tool
    .call({ tool: ARCHIVE_TOOL, session_id: 'self', reason: 'The person pressed Archive on the strip' } as never)
    .then(
      ran => (ran.deny ? `Not archived: ${ran.deny}` : (ran.text ?? '')),
      (error: Error) => `Not archived: ${error.message}`,
    )
  await recordNotice($, said)
}

async function checkStatus($: EngineInterface, expectedEpoch: number): Promise<void> {
  if (sessionEpoch !== expectedEpoch) return
  await update($, notice, () => '')
  const busy = (await read($, sessions)).filter(each => each.isBusy)
  if (sessionEpoch !== expectedEpoch || busy.length === 0) return
  const tools = await $.tool.list().catch(() => [])
  if (sessionEpoch !== expectedEpoch) return
  const getSession = tools.find(tool => tool.name.endsWith('__get_session'))
  const listSessions = tools.find(tool => tool.name.endsWith('__list_sessions'))
  if (!getSession && !listSessions) {
    await recordNotice($, 'Status check failed: session status tool unavailable')
    return
  }
  const calls: ToolCall[] = getSession
    ? busy.map(each => ({ tool: getSession.name, session_id: each.id }))
    : [{ tool: listSessions!.name }]
  let refused = ''
  for (const call of calls) {
    if (sessionEpoch !== expectedEpoch) return
    const outcome = await $.tool.call(call as never).then(
      ran => ({ ran }),
      (error: Error) => ({ error: error.message }),
    )
    if (sessionEpoch !== expectedEpoch) return
    if ('error' in outcome) {
      refused ||= `Status check failed: ${outcome.error}`
      continue
    }
    if (isRefused(outcome.ran)) {
      const reason = outcome.ran.deny ?? (outcome.ran.text || 'refused')
      refused ||= `Status check failed: ${reason}`
      continue
    }
    await track($, held => afterCall(held, call, outcome.ran.text ?? ''))
  }
  if (sessionEpoch !== expectedEpoch) return
  const latestSessions = await read($, sessions)
  if (sessionEpoch !== expectedEpoch) return
  const tasks = Array.isArray(work.background_tasks) ? work.background_tasks : []
  work = { ...work, background_tasks: withSessions(tasks, latestSessions) }
  await count($)
  if (sessionEpoch !== expectedEpoch) return
  if (waitsIn(work) === 0) await check($)
  if (sessionEpoch !== expectedEpoch) return
  await recordNotice($, refused)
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
      sessionEpoch += 1
      beforeClear = await read($, sessions)
      await forget($)
      await inTurn(() => apply($, { kind: 'failing', stuckOn: '' }))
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
      else await update($, drill, saved => (saved.isAskOpen || saved.panel ? { ...drillFrom(saved), isAskOpen: false, panel: '' as const } : saved))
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
    const expectedEpoch = sessionEpoch
    const table = $.ui.resolve(e) as Table
    const { Box, Button, Text } = table
    const current = await read($, state)
    const stands = standing(current, e.props.isWorking)
    const action = bottomAction(stands, {
      canArchive: stands === 'done' && (await read($, canArchive)),
      canCheck: stands === 'waiting' && (await read($, sessions)).some(each => each.isBusy),
    })
    const told = redact(await read($, notice))
    const journal = await recorded($)
    const candidateDoing = stands === 'working' && isMidTurn(journal) ? doingOf(journal) : ''
    const rawDoing = candidateDoing === WORKING ? '' : candidateDoing
    let scene: Scene = {
      journal,
      drill: drillFrom(await read($, drill)),
      isWorking: e.props.isWorking,
      isDone: stands === 'done',
      columns: e.props.bodyColumns,
      isTerminal: e.surface === 'terminal',
      press: (change: (current: Drill) => Drill) => () => update($, drill, saved => change(drillFrom(saved))),
    }
    const wholeAsk = stands === 'needs' && scene.drill.isAskOpen ? journal.question || current.ask || current.waitingFor || '' : ''
    const waited = stands === 'waiting' ? waitingItems(work) : []
    const remaining = stands === 'left' || stands === 'stopped' ? hiddenAgain(current).steps.filter(step => step.content && step.status !== 'completed').map(step => step.content) : []
    const activePanel = scene.drill.panel === 'waiting' && waited.length > 0 ? { kind: 'waiting' as const, items: waited } : scene.drill.panel === 'halted' && remaining.length > 0 ? { kind: 'halted' as const, items: remaining } : null
    const wantsMoves = hasWork(journal) && (isMidTurn(journal) || !e.props.isWorking)
    const moves = wantsMoves ? (stands === 'done' ? finishedMoves(journal) : movesOf(journal, e.props.isWorking)) : []
    scene = { ...scene, moves }
    const isDoingRepeated = wantsMoves && isDoingInMoves(scene, rawDoing)
    const doingForMoves = isDoingRepeated ? '' : rawDoing
    scene = { ...scene, doing: doingForMoves }
    let moveRows = wantsMoves ? rowsOf(scene) : 0
    let extras = { columns: e.props.bodyColumns, action, told, doing: doingForMoves, wholeAsk }
    let full = view(current, e.props.isWorking, e.props.maxRows, extras)
    const failing = stands === 'stuck' ? stuckOn(journal) : null
    const failingMove = failing ? moveOf(scene, failing.id) : undefined
    const stuckAnchor =
      failingMove && failingMove.stepCount > ROWS_PER_PAGE
        ? { edge: 'center' as const, index: failingMove.stepIndex }
        : undefined
    let rowsHeld = full.reduce((sum, line) => sum + rowsWanted(line, e.props.bodyColumns), 0)
    const hasMoves = moveRows > 0 && rowsHeld + moveRows <= e.props.maxRows
    if (!hasMoves && isDoingRepeated) {
      extras = { ...extras, doing: rawDoing }
      full = view(current, e.props.isWorking, e.props.maxRows, extras)
      rowsHeld = full.reduce((sum, line) => sum + rowsWanted(line, e.props.bodyColumns), 0)
    }
    if (hasMoves && (hasOpenMove(scene) || activePanel !== null) && e.props.maxRows - rowsHeld - moveRows < 1) {
      if (extras.doing) {
        extras = { ...extras, doing: '' }
        full = view(current, e.props.isWorking, e.props.maxRows, extras)
        rowsHeld = full.reduce((sum, line) => sum + rowsWanted(line, e.props.bodyColumns), 0)
      }
      if (e.props.maxRows - rowsHeld - moveRows < 1) {
        scene = { ...scene, hideGoal: true }
        moveRows = rowsOf(scene)
      }
      if (e.props.maxRows - rowsHeld - moveRows < 1) {
        scene = { ...scene, hideBar: true }
        moveRows = rowsOf(scene)
      }
    }
    const lines = hasMoves ? view(current, e.props.isWorking, e.props.maxRows - moveRows, extras) : full
    const opening = { ...scene, openRows: e.props.maxRows - rowsHeld - moveRows }
    const isHeader = (tone: Line['tone']): boolean => tone === 'headline' || tone === 'doing' || tone === 'ask'
    const renderAction = (item: BottomAction) => {
      switch (item.kind) {
        case 'archive':
          return <Button key="archive" label={item.label} onPress={() => archive($)} />
        case 'check':
          return <Button key="check" label={item.label} onPress={() => checkStatus($, expectedEpoch)} />
        default: {
          const _exhaustive: never = item.kind
          return _exhaustive
        }
      }
    }
    const drawLine = (line: Line) =>
      line.tone === 'action' ? (
        renderAction(line.action)
      ) : line.tone === 'headline' && stands === 'needs' ? (
        <Button key="needs" plain label={line.text} onPress={scene.press(pressNeeds)}>
          <Text bold maxLines={line.rows}>
            {line.text}
          </Text>
        </Button>
      ) : line.tone === 'headline' && stands === 'stuck' && failing && failingMove ? (
        <Button key="stuck" plain label={line.text} onPress={scene.press(pressStuck(failingMove.id, failing.id, failingMove.isPlan, stuckAnchor))}>
          <Text bold maxLines={line.rows}>
            {line.text}
          </Text>
        </Button>
      ) : line.tone === 'headline' && stands === 'waiting' && waited.length > 0 ? (
        <Button key="waiting" plain label={line.text} onPress={scene.press(pressWaiting)}>
          <Text bold maxLines={line.rows}>
            {line.text}
          </Text>
        </Button>
      ) : line.tone === 'headline' && (stands === 'left' || stands === 'stopped') && remaining.length > 0 ? (
        <Button key="halted" plain label={line.text} onPress={scene.press(pressHalted)}>
          <Text bold maxLines={line.rows}>
            {line.text}
          </Text>
        </Button>
      ) : (
        <Text bold={line.tone === 'headline'} color={line.tone === 'told' ? 'warning' : undefined} wrap={line.tone === 'doing' ? 'truncate-end' : undefined} maxLines={line.rows}>
          {line.text}
        </Text>
      )
    const below = await next(e)

    return (
      <Box flexDirection="column">
        {lines.filter(line => isHeader(line.tone)).map(drawLine)}
        {hasMoves && movesRow(table, opening)}
        {hasMoves && !activePanel && openMove(table, opening)}
        {activePanel && statusPanel(table, opening, { ...activePanel, room: e.props.maxRows - rowsHeld - (hasMoves ? moveRows : 0) })}
        {lines.filter(line => !isHeader(line.tone)).map(drawLine)}
        {below}
      </Box>
    )
  })
}
