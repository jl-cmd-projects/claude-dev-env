import type { Elements, RenderElement } from 'claude-code'

import type { Action, ActionOutcome, Drill, Journal } from '../types'
import { ROWS_PER_PAGE, anchorAt, foldRun, isOpen, pageSize, pressAction, pressClose, pressMove, pressPart, pressRun, pressStep, showMore, showOlder, shownOf } from './drill.ts'
import type { Shown } from './drill.ts'
import { finishedMoves, movesOf, stepMarksOf } from './moves.ts'
import type { MoveView } from './moves.ts'
import { DOTS_PER_PAGE, LONG_RUN, newest, paged, partsOf, runsOf } from './ribbon.ts'
import type { Part } from './ribbon.ts'
import { plainOnly, samePhrase } from './plain.ts'
import { redact } from './redact.ts'
import { rowsWanted } from './strip.ts'
import { cellsOf, clipCells } from './text.ts'
import { actionWords, glyphOf, goalOf, partWords } from './view.ts'
import type { Mark, StepView } from './view.ts'

export type Table = Pick<Elements['desktop'], 'Box' | 'Button' | 'Text'>
export type Press = (next: (drill: Drill) => Drill) => () => Promise<unknown>
export type Scene = { journal: Journal; drill: Drill; isWorking: boolean; isDone: boolean; columns: number; isTerminal: boolean; press: Press; openRows?: number; hideGoal?: boolean; hideBar?: boolean; doing?: string; moves?: readonly MoveView[] }
type Sign = { glyph: string; ink: string }
type Focus = 'none' | 'lit' | 'faded'

const GAP = 1
const GOAL_GLYPH = '⚑'
const OPEN_GLYPH = '▾'
const INDENT = 2
const MARK_CELLS = 2
const WIDEST_TITLE = 0.5
const TITLE_GAP = 2
const DOT_WIDTH = 5
const EARLIER = 'Earlier'
const FOLD = 'Fold'
const CLOSE = '✕ Close'
const LEARNED = 'Learned: '
const SHORT_TITLE_CELLS = 20
const LABEL_ROOM = 4
const FEWEST_LABEL_CELLS = 14
const NARROW = 72
const CELLS_PER_GAPPED_SEGMENT = 2
const BAR_HEIGHT = 0.3
const HOVER_MAX_CELLS = 64
const OUTCOME_LABELS: Record<ActionOutcome, string> = { running: 'Running', passed: 'Passed', failed: 'Failed', stopped: 'Stopped' }
const MARKS: Record<Mark, Sign> = {
  done: { glyph: '✓', ink: 'success' },
  now: { glyph: '▶', ink: 'suggestion' },
  planned: { glyph: '○', ink: 'inactive' },
}

const OUTCOMES: Record<ActionOutcome, Sign & { word: string }> = {
  running: { glyph: '▶', ink: 'suggestion', word: 'running' },
  passed: { glyph: '✓', ink: 'success', word: '' },
  failed: { glyph: '✕', ink: 'error', word: 'failed' },
  stopped: { glyph: '⊘', ink: 'inactive', word: 'stopped' },
}

const trackOf = ({ isTerminal }: Scene): string => (isTerminal ? 'userMessageBackground' : 'promptBorder')

const movesIn = (scene: Scene): readonly MoveView[] => scene.moves ?? (scene.isDone ? finishedMoves(scene.journal) : movesOf(scene.journal, scene.isWorking))

export const hasOpenMove = (scene: Scene): boolean => movesIn(scene).some(each => isOpen(scene.drill, each.id, each.isPlan))

export const moveOf = (scene: Scene, actionId: string): { id: string; isPlan: boolean; stepIndex: number; stepCount: number } | undefined => {
  for (const move of movesIn(scene)) {
    const stepIndex = move.steps.findIndex(step => step.actions.some(action => action.id === actionId))
    if (stepIndex !== -1) return { id: move.id, isPlan: move.isPlan, stepIndex, stepCount: move.steps.length }
  }
  return undefined
}

export const isDoingInMoves = (scene: Scene, doing: string): boolean =>
  doing !== '' && movesIn(scene).some(move => move.mark === 'now' && samePhrase(move.label, doing))

function goalIn(scene: Scene): string {
  const { journal, hideGoal, doing = '' } = scene
  if (hideGoal) return ''
  const goal = goalOf(journal)
  if (!goal || (doing !== '' && samePhrase(goal, doing))) return ''
  return movesIn(scene).some(move => samePhrase(move.label, goal)) ? '' : goal
}

const roomFor = (words: string): number => Math.max(FEWEST_LABEL_CELLS, cellsOf(words)) + LABEL_ROOM
const cellsNeeded = (moves: readonly MoveView[]): number => moves.reduce((sum, move) => sum + roomFor(move.label) + GAP, 0)
const isBeside = (goal: string, moves: readonly MoveView[], columns: number): boolean => cellsNeeded(moves) + roomFor(goal) <= columns

export function rowsOf(scene: Scene): number {
  const moves = movesIn(scene)
  const goal = goalIn(scene)
  if (scene.columns < NARROW) return moves.length + (goal ? 1 : 0)
  const base = scene.hideBar ? 1 : 2
  return goal && !isBeside(goal, moves, scene.columns) ? base + 1 : base
}

function bar({ Box }: Table, scene: Scene, marks: readonly Mark[], width: number): RenderElement {
  const height = scene.isTerminal ? 1 : BAR_HEIGHT
  const gap = marks.length * CELLS_PER_GAPPED_SEGMENT <= width ? GAP : 0
  return (
    <Box width={width} height={height}>
      {marks.map(mark => (
        <Box width={`${Math.floor(100 / marks.length)}%`} paddingRight={gap}>
          <Box width="100%" height={height} backgroundColor={mark === 'planned' ? trackOf(scene) : MARKS[mark].ink} />
        </Box>
      ))}
    </Box>
  )
}

function marked({ Box, Text }: Table, gap: number, { glyph, ink }: Sign, name: RenderElement): RenderElement {
  return (
    <Box gap={gap}>
      <Box flexShrink={0}>
        <Text color={ink}>{glyph}</Text>
      </Box>
      <Box flexShrink={1} minWidth={0}>
        {name}
      </Box>
    </Box>
  )
}

const nameOf = (words: string, width: number, isShown: boolean): string => `${clipCells(words, width - LABEL_ROOM)}${isShown ? ` ${OPEN_GLYPH}` : ''}`

function moveButton(table: Table, scene: Scene, move: MoveView, width: number): RenderElement {
  const { Button } = table
  const { drill, isTerminal, press, openRows } = scene
  const label = nameOf(move.label, width, openRows !== 0 && isOpen(drill, move.id, move.isPlan))
  return marked(table, isTerminal ? GAP : 0, MARKS[move.mark], <Button key={`move:${move.id}`} plain label={label} dimColor={move.mark === 'planned'} onPress={press(pressMove(move.id, move.isPlan))} />)
}

const withOutcome = (words: string, outcome: ActionOutcome): string => [words, OUTCOMES[outcome].word].filter(Boolean).join(' ')
const inWords = (action: Action): string => withOutcome(actionWords(action), action.outcome)
const outcomeOfAll = (actions: readonly Action[]): ActionOutcome => (actions.some(action => action.outcome === 'running') ? 'running' : (actions.at(-1)?.outcome ?? 'passed'))
const titleRows = (step: StepView, width: number): number => rowsWanted({ text: `${step.title} ${OPEN_GLYPH}`, tone: 'step' }, width)

const heightOf = (steps: readonly StepView[], width: number): number => steps.reduce((sum, step) => sum + titleRows(step, width), 0)

type Fitting = Shown & { isCut: boolean; isConstrained: boolean }

function fitting(steps: readonly StepView[], drill: Drill, rows: number, width: number): Fitting {
  const { pages, anchor } = drill
  const all = shownOf(steps, pages, pageSize(pages), anchor)
  const around = Number(all.hasEarlier) + Number(all.hasLater) + 1
  if (heightOf(all.steps, width) + around <= rows) return { ...all, isCut: false, isConstrained: false }
  const limit = Math.min(pageSize(pages), steps.length)
  for (let most = limit; most > 0; most -= 1) {
    const fewer = shownOf(steps, pages, most, anchor)
    const nav = Number(fewer.hasEarlier) + Number(fewer.hasLater) + 1
    if (heightOf(fewer.steps, width) + nav <= rows) return { ...fewer, isCut: false, isConstrained: true }
  }
  const bare = { hasEarlier: false, hasLater: false }
  for (let most = limit; most > 0; most -= 1) {
    const fewer = shownOf(steps, pages, most, anchor)
    if (heightOf(fewer.steps, width) + 1 <= rows) return { ...fewer, ...bare, isCut: false, isConstrained: true }
  }
  return { ...shownOf(steps, pages, 1, anchor), ...bare, isCut: steps.length > 0, isConstrained: true }
}

type Tile = { kind: 'dot'; action: Action } | { kind: 'stack'; first: Action; held: readonly Action[] } | { kind: 'fold'; first: Action; held: readonly Action[] }
type Ribbon = { tiles: readonly Tile[]; hasEarlier: boolean }
type Columns = { titleCells: number; dotCells: number }
type Layout = Columns & { ribbons: ReadonlyMap<string, Ribbon>; taken: number }

const dotsOf = (actions: readonly Action[]): Tile[] => actions.map(action => ({ kind: 'dot', action }))

function tilesOf(actions: readonly Action[], recent: readonly Action[], isUnfolded: (held: readonly Action[]) => boolean): Ribbon {
  const runs = runsOf(actions).filter(held => held.some(action => recent.includes(action)))
  const tiles = runs.flatMap((held): Tile[] => {
    const [first] = held
    if (!first) return []
    if (held.length < LONG_RUN) return dotsOf(held)
    return isUnfolded(held) ? [...dotsOf(held), { kind: 'fold', first, held }] : [{ kind: 'stack', first, held }]
  })
  return { tiles, hasEarlier: runs[0]?.[0] !== actions[0] }
}

const grown = (actions: readonly Action[], pages: number, isUnfolded: (held: readonly Action[]) => boolean): Ribbon =>
  tilesOf(actions, newest(actions, DOTS_PER_PAGE * pages, () => false), isUnfolded)

const cellsOfTile = (tile: Tile, isTerminal: boolean): number => (tile.kind === 'fold' ? FOLD.length : !isTerminal ? DOT_WIDTH : tile.kind === 'stack' ? 2 : 1)

function ribbonHeight({ isTerminal }: Scene, { tiles, hasEarlier }: Ribbon, cells: number): number {
  let rows = hasEarlier ? 1 : 0
  let filled = hasEarlier ? EARLIER.length : 0
  for (const tile of tiles) {
    const width = cellsOfTile(tile, isTerminal)
    if (rows === 0 || filled + GAP + width > cells) {
      rows += 1
      filled = width
    } else filled += GAP + width
  }
  return rows * (isTerminal ? 1 : 1 + BAR_HEIGHT)
}

const rowHeight = (scene: Scene, step: StepView, ribbon: Ribbon, { titleCells, dotCells }: Columns): number =>
  Math.max(titleRows(step, titleCells - MARK_CELLS), ribbonHeight(scene, ribbon, dotCells))

function newestRow(scene: Scene, step: StepView, cells: number): Ribbon {
  const { drill } = scene
  const { tiles } = tilesOf(step.actions, newest(step.actions, DOTS_PER_PAGE, () => false), () => false)
  const isPressed = (tile: Tile): boolean => (tile.kind === 'dot' ? tile.action.id === drill.actionId : tile.held.some(action => action.id === drill.actionId))
  let most = tiles.length
  while (most > 1 && ribbonHeight(scene, { tiles: tiles.slice(-most), hasEarlier: false }, cells) > ribbonHeight(scene, { tiles: tiles.slice(-1), hasEarlier: false }, cells)) most -= 1
  return { tiles: newest(tiles, most, isPressed), hasEarlier: false }
}

function layoutOf(scene: Scene, { steps, hasEarlier, hasLater }: Shown): Layout | null {
  const { columns, drill, openRows = Infinity } = scene
  const longest = Math.max(0, ...steps.map(step => cellsOf(step.title))) + LABEL_ROOM
  const around = Number(hasEarlier) + Number(hasLater) + 1
  if (!steps.some(step => step.actions.length > 0)) {
    return { titleCells: longest, dotCells: 0, ribbons: new Map(), taken: around + heightOf(steps, columns - INDENT - MARK_CELLS) }
  }
  const besideOneDot = columns - INDENT - TITLE_GAP - DOT_WIDTH
  const widest = Math.max(Math.floor(columns * WIDEST_TITLE), Math.min(SHORT_TITLE_CELLS, besideOneDot))
  const titleCells = Math.min(longest, widest)
  const shape = { titleCells, dotCells: columns - INDENT - titleCells - TITLE_GAP }
  const laid = (ribbonOf: (step: StepView) => Ribbon): Layout => {
    const ribbons = new Map(steps.map(step => [step.id, ribbonOf(step)]))
    return { ...shape, ribbons, taken: steps.reduce((sum, step) => sum + rowHeight(scene, step, ribbons.get(step.id)!, shape), around) }
  }
  const fits = ({ taken }: Layout): boolean => taken + 1 <= openRows
  for (let pages = drill.dotPages; pages > 0; pages -= 1) {
    const full = laid(step => grown(step.actions, pages, () => false))
    if (!fits(full)) continue
    const canGrow = pages === drill.dotPages && fits(laid(step => grown(step.actions, pages + 1, () => false)))
    if (canGrow) return full
    let hasClearedEarlier = false
    const noEarlier = new Map<string, Ribbon>()
    for (const [id, ribbon] of full.ribbons) {
      if (ribbon.hasEarlier) {
        hasClearedEarlier = true
        noEarlier.set(id, { ...ribbon, hasEarlier: false })
      } else {
        noEarlier.set(id, ribbon)
      }
    }
    if (!hasClearedEarlier) return full
    return { ...full, ribbons: noEarlier, taken: steps.reduce((sum, step) => sum + rowHeight(scene, step, noEarlier.get(step.id)!, shape), around) }
  }
  const short = laid(step => newestRow(scene, step, shape.dotCells))
  return fits(short) ? short : null
}

function unfolded(scene: Scene, step: StepView, folded: Ribbon, shape: Columns, spare: number): Ribbon | null {
  const { drill } = scene
  const isMeant = (held: readonly Action[]): boolean => held.some(action => action.id === drill.runId || action.id === drill.actionId)
  const run = runsOf(step.actions).find(held => held.length >= LONG_RUN && isMeant(held))
  const [first] = run ?? []
  if (!run || !first) return null
  const room = rowHeight(scene, step, folded, shape) + spare
  const all = { ...grown(step.actions, drill.dotPages, isMeant), hasEarlier: folded.hasEarlier }
  if (rowHeight(scene, step, all, shape) <= room) return all
  for (let size = run.length - 1; size > 0; size -= 1) {
    const page: Ribbon = { tiles: [...dotsOf(paged(run, size, drill.dotPages)), { kind: 'fold', first, held: run }], hasEarlier: true }
    if (rowHeight(scene, step, page, shape) <= room) return page
  }
  return null
}

const focusOf = ({ drill }: Scene, actions: readonly Action[]): Focus =>
  drill.actionId === '' ? 'none' : actions.some(action => action.id === drill.actionId) ? 'lit' : 'faded'

function face({ Text }: Table, scene: Scene, glyph: string, actions: readonly Action[]): RenderElement {
  const focus = focusOf(scene, actions)
  return (
    <Text color={scene.isTerminal ? OUTCOMES[outcomeOfAll(actions)].ink : undefined} bold={focus === 'lit'} dimColor={focus === 'faded'}>
      {glyph}
    </Text>
  )
}

const countLabel = (count: number, noun: string): string => `${count} ${noun}${count === 1 ? '' : 's'}`

const learnedNote = (step: StepView, moveLabel = ''): string => {
  const learned = plainOnly(step.learned)
  if (!learned || samePhrase(learned, step.title) || (moveLabel !== '' && samePhrase(learned, moveLabel))) return ''
  return `${LEARNED}${learned}`
}

function hoverCard({ Box, Text }: Table, scene: Scene, lines: readonly string[]): RenderElement | null {
  if (scene.isTerminal) return null
  const shown = lines
    .map(line => clipCells(redact(line).replace(/\s+/g, ' ').trim(), HOVER_MAX_CELLS))
    .filter(Boolean)
  if (shown.length === 0) return null
  return (
    <Box position="absolute" display="none" hover={{ display: 'flex' }} flexDirection="column" paddingX={1}>
      {shown.map((line, index) => (
        <Text dimColor={index > 0} wrap="wrap">
          {line}
        </Text>
      ))}
    </Box>
  )
}

function anchored(table: Table, scene: Scene, key: string, content: RenderElement, summary: readonly string[]): RenderElement {
  if (scene.isTerminal) return content
  const { Box } = table
  return (
    <Box key={key} flexDirection="column">
      {content}
      {hoverCard(table, scene, summary)}
    </Box>
  )
}

function moveSummary(move: MoveView, marks: readonly Mark[]): string[] {
  let done = 0
  let active = 0
  let planned = 0
  let failedAction: Action | undefined
  let activeStep: StepView | undefined
  let hasSeenStarted = false
  let nextPlanned: StepView | undefined
  let learned = ''
  for (let i = 0; i < move.steps.length; i += 1) {
    const step = move.steps[i]!
    const mark = marks[i]
    if (mark === 'done') {
      done += 1
      hasSeenStarted = true
    } else if (mark === 'now') {
      active += 1
      hasSeenStarted = true
    } else if (mark === 'planned') {
      planned += 1
      if (hasSeenStarted && !nextPlanned) nextPlanned = step
    }
    if (move.mark === 'now' && mark === 'now' && (step.id === move.currentId || !activeStep)) activeStep = step
    const note = learnedNote(step, move.label)
    if (note) learned = note
    for (let j = step.actions.length - 1; j >= 0; j -= 1) {
      if (step.actions[j]!.outcome === 'failed') {
        failedAction = step.actions[j]
        break
      }
    }
  }
  const counts = [done && `${done} done`, active && `${active} active`, planned && `${planned} planned`].filter(Boolean).join(', ') || 'No steps yet'
  const activeAction = activeStep?.actions.at(-1)
  const actionDetail = activeAction && !samePhrase(inWords(activeAction), move.label) ? `Now: ${inWords(activeAction)}` : ''
  const detail = failedAction
    ? `Failed: ${actionWords(failedAction)}`
    : activeStep
      ? activeStep.title && !samePhrase(activeStep.title, move.label)
        ? `Now: ${activeStep.title}`
        : actionDetail || learned
      : learned
  const failedReason = failedAction?.reason ?? ''
  const detailSubject = detail.replace(/^(?:Now|Failed|Learned):\s*/i, '')
  const nextLine =
    nextPlanned?.title && !samePhrase(nextPlanned.title, move.label) && nextPlanned.title !== detail && !samePhrase(nextPlanned.title, detailSubject)
      ? `Next: ${nextPlanned.title}`
      : ''
  return [counts, detail, failedReason, nextLine]
}

function stepSummary(step: StepView, { moveLabel = '', hasInlineLearned = false, litActionId = '' } = {}): string[] {
  let failedCount = 0
  let helperTotal = 0
  let latestFailed: Action | undefined
  let running: Action | undefined
  for (const action of step.actions) {
    helperTotal += action.helperCalls
    if (action.outcome === 'failed') {
      failedCount += 1
      latestFailed = action
    } else if (action.outcome === 'running') running = action
  }
  const counts =
    step.actions.length === 0
      ? 'No actions yet'
      : failedCount > 0
        ? `${countLabel(step.actions.length, 'action')} (${failedCount} failed)`
        : countLabel(step.actions.length, 'action')
  const line1 = helperTotal > 0 ? `${counts} · ${countLabel(helperTotal, 'helper call')}` : counts
  const note = hasInlineLearned ? '' : learnedNote(step, moveLabel)
  const failedDetail = latestFailed && latestFailed.id !== litActionId ? `Failed: ${actionWords(latestFailed)}` : ''
  const failedReason = !note && failedDetail && latestFailed?.reason ? latestFailed.reason : ''
  const runningDetail = running && running.id !== litActionId && !samePhrase(actionWords(running), step.title) ? `Now: ${actionWords(running)}` : ''
  const detail = note || failedDetail || runningDetail
  return [line1, detail, failedReason]
}

function tileSummary(tile: Extract<Tile, { kind: 'dot' | 'stack' }>): string[] {
  if (tile.kind === 'dot') {
    const outcome = OUTCOME_LABELS[tile.action.outcome]
    const status = tile.action.helperCalls > 0 ? `${outcome} (${countLabel(tile.action.helperCalls, 'helper call')})` : outcome
    const head = `${actionWords(tile.action)} · ${status}`
    return tile.action.outcome === 'failed' && tile.action.reason ? [head, tile.action.reason] : [head]
  }
  let failedCount = 0
  let latestFailed: Action | undefined
  for (const action of tile.held) {
    if (action.outcome === 'failed') {
      failedCount += 1
      latestFailed = action
    }
  }
  const status = failedCount > 0 ? `${failedCount} failed` : OUTCOME_LABELS[outcomeOfAll(tile.held)].toLowerCase()
  const firstWords = actionWords(tile.first)
  const lastWords = actionWords(tile.held.at(-1)!)
  const span = firstWords === lastWords ? firstWords : `${firstWords} -> ${lastWords}`
  const summary = [`${countLabel(tile.held.length, 'action')} (${status})`, span]
  if (latestFailed?.reason) summary.push(`Failed: ${latestFailed.reason}`)
  return summary
}

function underlined(table: Table, scene: Scene, actions: readonly Action[], button: RenderElement, hoverKey: string, summary: readonly string[]): RenderElement {
  if (scene.isTerminal) return button
  const { Box } = table
  const color = focusOf(scene, actions) === 'faded' ? trackOf(scene) : OUTCOMES[outcomeOfAll(actions)].ink
  return (
    <Box key={hoverKey} flexDirection="column" width={DOT_WIDTH} flexShrink={0} alignItems="center">
      {button}
      <Box width="100%" height={BAR_HEIGHT} backgroundColor={color} />
      {hoverCard(table, scene, summary)}
    </Box>
  )
}

function tileOf(table: Table, scene: Scene, tile: Tile): RenderElement {
  const { Button } = table
  const { press } = scene
  if (tile.kind === 'fold') return <Button key={`fold:${tile.first.id}`} plain dimColor label={FOLD} onPress={press(foldRun(tile.held.map(action => action.id)))} />
  const held = tile.kind === 'dot' ? [tile.action] : tile.held
  const glyph = tile.kind === 'dot' ? glyphOf(tile.action) : `${glyphOf(tile.first)}…`
  const isFaded = focusOf(scene, held) === 'faded'
  const hoverKey = tile.kind === 'dot' ? `hover:dot:${tile.action.id}` : `hover:run:${tile.first.id}`
  const button =
    tile.kind === 'dot' ? (
      <Button key={`dot:${tile.action.id}`} plain label={glyph} dimColor={isFaded} onPress={press(pressAction(tile.action.id))}>
        {face(table, scene, glyph, held)}
      </Button>
    ) : (
      <Button key={`run:${tile.first.id}`} plain label={glyph} dimColor={isFaded} onPress={press(pressRun(tile.first.id, tile.held.at(-1)?.id))}>
        {face(table, scene, glyph, held)}
      </Button>
    )
  const isLitDot = tile.kind === 'dot' && focusOf(scene, held) === 'lit'
  return underlined(table, scene, held, button, hoverKey, isLitDot ? [] : tileSummary(tile))
}

function ribbonRow(table: Table, scene: Scene, step: StepView, { tiles, hasEarlier }: Ribbon): RenderElement {
  const { Box, Button } = table
  return (
    <Box flexGrow={1} flexShrink={1} minWidth={0} flexWrap="wrap" columnGap={GAP}>
      {hasEarlier && <Button key={`earlier:${step.id}`} plain dimColor label={EARLIER} onPress={scene.press(showOlder)} />}
      {tiles.map(tile => tileOf(table, scene, tile))}
    </Box>
  )
}

type Lines = { words: RenderElement[]; left: number }
type PartView = { rows: RenderElement[]; shown: ReadonlySet<string> }
export type DetailView = { node: RenderElement; shown: ReadonlySet<string> }

const partLabel = (part: Part, width: number): string =>
  withOutcome(clipCells(partWords(part.label, part.actions), width - MARK_CELLS - LABEL_ROOM), outcomeOfAll(part.actions))

const actionLabel = (action: Action, width: number): string =>
  withOutcome(clipCells(actionWords(action), width - INDENT - MARK_CELLS - LABEL_ROOM), action.outcome)

const lineKey = (outcome: ActionOutcome, text: string): string => `${OUTCOMES[outcome].glyph} ${text}`

function partRow(table: Table, scene: Scene, part: Part, isShown: boolean, width: number): RenderElement {
  const { Button } = table
  const { isTerminal, press } = scene
  const [first] = part.actions
  const outcome = outcomeOfAll(part.actions)
  const label = `${partLabel(part, width)}${isShown ? ` ${OPEN_GLYPH}` : ''}`
  const next = part.actions.length === 1 ? pressAction(first!.id) : pressPart(part.id)
  return marked(table, isTerminal ? GAP : 0, OUTCOMES[outcome], <Button key={`part:${part.id}`} plain label={label} onPress={press(next)} />)
}

function actionRow(table: Table, scene: Scene, action: Action, width: number): RenderElement {
  const { Box, Button } = table
  const { isTerminal, press } = scene
  const label = actionLabel(action, width)
  return (
    <Box paddingLeft={INDENT}>
      {marked(table, isTerminal ? GAP : 0, OUTCOMES[action.outcome], <Button key={`action:${action.id}`} plain label={label} onPress={press(pressAction(action.id))} />)}
    </Box>
  )
}

function partLines(table: Table, scene: Scene, step: StepView, room: number, width: number): PartView {
  const { Box, Button } = table
  const { drill, press } = scene
  const parts = partsOf(step.actions)
  const open = parts.find(part => part.id === drill.partId && part.actions.length > 1)
  const earlier = (key: string): RenderElement => <Button key={`earlier:${key}`} plain dimColor label={EARLIER} onPress={press(showOlder)} />
  const size = ROWS_PER_PAGE * drill.dotPages
  const shown = newest(parts, size, part => part === open)
  const recent = open ? newest(open.actions, size, action => action.id === drill.actionId) : []
  const isPartCut = shown.length < parts.length
  const isActionCut = open !== undefined && recent.length < open.actions.length
  const shownParts = (listed: readonly Part[], actions: readonly Action[]): ReadonlySet<string> =>
    new Set([
      ...listed.map(part => lineKey(outcomeOfAll(part.actions), partLabel(part, width))),
      ...actions.map(action => lineKey(action.outcome, actionLabel(action, width))),
    ])
  if (shown.length + recent.length + Number(isPartCut) + Number(isActionCut) <= room) {
    const actionsUnder = (part: Part): RenderElement[] =>
      part === open ? [...(isActionCut ? [<Box paddingLeft={INDENT}>{earlier(part.id)}</Box>] : []), ...recent.map(action => actionRow(table, scene, action, width))] : []
    return {
      rows: [...(isPartCut ? [earlier(`parts:${step.id}`)] : []), ...shown.flatMap(part => [partRow(table, scene, part, part === open, width), ...actionsUnder(part)])],
      shown: shownParts(shown, recent),
    }
  }
  if (open) {
    const left = room - 1
    const page = left > 0 ? paged(open.actions, Math.max(1, left - 1), drill.dotPages) : []
    return {
      rows: [partRow(table, scene, open, true, width), ...(left > 1 ? [earlier(open.id)] : []), ...page.map(action => actionRow(table, scene, action, width))],
      shown: shownParts([open], page),
    }
  }
  const page = paged(parts, Math.max(1, room - 1), drill.dotPages)
  return {
    rows: [...(room > 1 ? [earlier(`parts:${step.id}`)] : []), ...page.map(part => partRow(table, scene, part, false, width))],
    shown: shownParts(page, []),
  }
}

export function stepDetail(table: Table, scene: Scene, step: StepView, room: number, isTitleCut = false, moveLabel = ''): DetailView | null {
  const { Box, Text } = table
  if (room < 1) return null
  const width = scene.columns - INDENT - INDENT
  const said = (words: string, isBold: boolean, { words: held, left }: Lines): Lines => {
    if (words === '' || left < 1) return { words: held, left }
    const rows = rowsWanted({ text: words, tone: 'step' }, width)
    const isWhole = rows <= left
    const line = (
      <Text bold={isBold} wrap={isWhole ? 'wrap' : 'truncate-end'}>
        {words}
      </Text>
    )
    return { words: [...held, line], left: left - (isWhole ? rows : 1) }
  }
  const note = learnedNote(step, moveLabel)
  const titled = isTitleCut ? said(step.title, true, { words: [], left: room }) : { words: [], left: room }
  const head = said(note, false, titled)
  const parts = head.left >= 1 && step.actions.length > 0 ? partLines(table, scene, step, Math.floor(head.left), width) : null
  return {
    node: (
      <Box flexDirection="column" paddingLeft={INDENT}>
        {head.words}
        {head.left >= 1 && step.actions.length === 0 && <Text dimColor>Nothing yet</Text>}
        {parts?.rows}
      </Box>
    ),
    shown: parts?.shown ?? new Set(),
  }
}

export function openMove(table: Table, scene: Scene): RenderElement | null {
  const { Box, Button, Text } = table
  const { columns, drill, isTerminal, press, openRows = Infinity } = scene
  const move = movesIn(scene).find(each => isOpen(drill, each.id, each.isPlan))
  if (!move || openRows < 1) return null
  const marks = stepMarksOf(move)
  const shown = fitting(move.steps, drill, openRows, columns - INDENT - MARK_CELLS)
  const { steps, from, hasEarlier, hasLater, isCut, isConstrained } = shown
  const isOneRow = openRows === 1
  const layout = layoutOf(scene, shown)
  const isLitDrawn = steps.some(step => step.actions.some(action => action.id === drill.actionId))
  const drawn: Scene = { ...scene, drill: { ...drill, actionId: isLitDrawn ? drill.actionId : '' } }
  let pressed: Action | undefined
  if (layout && drill.actionId !== '') for (const step of steps) if ((pressed = step.actions.find(action => action.id === drill.actionId))) break
  let spare = layout ? openRows - layout.taken : 0
  const ribbons = new Map(layout?.ribbons)
  for (const step of layout ? steps : []) {
    const folded = ribbons.get(step.id)
    if (!folded) continue
    const reserved = Number(pressed !== undefined)
    let wider = unfolded(drawn, step, folded, layout!, spare - reserved)
    if (reserved > 0 && drill.runId !== '') {
      const full = unfolded(drawn, step, folded, layout!, spare)
      const isBetter = full !== null && (wider === null || full.tiles.length > wider.tiles.length || (!full.hasEarlier && wider.hasEarlier))
      if (isBetter) {
        wider = full
        pressed = undefined
      }
    }
    if (!wider) continue
    spare -= rowHeight(drawn, step, wider, layout!) - rowHeight(drawn, step, folded, layout!)
    ribbons.set(step.id, wider)
  }
  const shownScene: Scene = pressed ? drawn : { ...drawn, drill: { ...drawn.drill, actionId: '' } }
  const wordRows = pressed ? rowsWanted({ text: inWords(pressed), tone: 'step' }, columns - INDENT - INDENT - MARK_CELLS) : 0
  const isWordsWhole = wordRows <= spare
  spare -= pressed ? (isWordsWhole ? wordRows : 1) : 0
  const hasOpenDetail = !isOneRow && !isCut && steps.some(step => step.id === drill.stepId)
  const hasLitReason = pressed?.outcome === 'failed' && Boolean(pressed.reason) && !isOneRow && !hasOpenDetail && spare >= 1
  if (hasLitReason) spare -= 1
  const inlineLearned = new Map<string, string>()
  if (!hasOpenDetail && !isOneRow && !isCut) {
    for (const step of steps) {
      if (spare < 1) break
      const note = learnedNote(step, move.label)
      if (!note) continue
      inlineLearned.set(step.id, note)
      spare -= 1
    }
  }
  const isAnchored = isConstrained || drill.anchor !== undefined
  const cutCells = columns - INDENT - MARK_CELLS - LABEL_ROOM - (isOneRow ? cellsOf(CLOSE) + GAP : 0)
  return (
    <Box flexDirection={isOneRow ? 'row' : 'column'} gap={isOneRow ? GAP : 0} paddingLeft={INDENT}>
      {hasEarlier && <Button key="earlier:steps" plain dimColor label={EARLIER} onPress={press(isAnchored ? anchorAt('end', from - 1) : showMore)} />}
      {steps.map(step => {
        const mark = marks[move.steps.indexOf(step)]!
        const words = isCut || isOneRow ? clipCells(step.title, cutCells) : step.title
        const detail = drill.stepId === step.id && !isOneRow && !isCut ? stepDetail(table, shownScene, step, spare, words !== step.title, move.label) : null
        const preview = inlineLearned.get(step.id)
        const label = `${words}${detail ? ` ${OPEN_GLYPH}` : ''}`
        const name = marked(table, isTerminal ? GAP : 0, MARKS[mark], <Button key={`step:${step.id}`} plain label={label} dimColor={mark === 'planned'} onPress={press(pressStep(step.id, step.actions.map(action => action.id)))} />)
        const ribbon = ribbons.get(step.id)
        const active = pressed && step.actions.includes(pressed) ? pressed : undefined
        const lit = active && !detail?.shown.has(lineKey(active.outcome, inWords(active))) ? active : undefined
        const stepHover = detail ? [] : stepSummary(step, { moveLabel: move.label, hasInlineLearned: Boolean(preview), litActionId: lit?.id ?? '' })
        const stepAnchor = anchored(table, shownScene, `hover:step:${step.id}`, name, stepHover)
        return (
          <Box flexDirection="column">
            {ribbon ? (
              <Box gap={TITLE_GAP}>
                <Box width={layout!.titleCells} flexShrink={0}>
                  {stepAnchor}
                </Box>
                {ribbonRow(table, shownScene, step, ribbon)}
              </Box>
            ) : (
              stepAnchor
            )}
            {lit && (
              <Box flexDirection="column" paddingLeft={INDENT}>
                {marked(table, GAP, OUTCOMES[lit.outcome], <Text wrap={isWordsWhole ? 'wrap' : 'truncate-end'}>{inWords(lit)}</Text>)}
                {hasLitReason && lit.outcome === 'failed' && lit.reason && (
                  <Box paddingLeft={MARK_CELLS}>
                    <Text dimColor wrap="truncate-end">
                      {lit.reason}
                    </Text>
                  </Box>
                )}
              </Box>
            )}
            {preview && (
              <Box paddingLeft={INDENT}>
                <Text dimColor wrap="truncate-end">{preview}</Text>
              </Box>
            )}
            {detail?.node}
          </Box>
        )
      })}
      {steps.length === 0 && <Text dimColor>Nothing yet</Text>}
      {hasLater && <Button key="later:steps" plain dimColor label="Later" onPress={press(isAnchored ? anchorAt('start', from + steps.length) : showMore)} />}
      <Button key="close" plain dimColor label={CLOSE} onPress={press(pressClose)} />
    </Box>
  )
}

const STATUS_PREFIX = { waiting: '⏳ ', halted: '○ ' } as const

export function statusPanel(
  { Box, Button, Text }: Table,
  scene: Scene,
  { kind, items, room }: { kind: 'waiting' | 'halted'; items: readonly string[]; room: number },
): RenderElement | null {
  if (room < 1 || items.length === 0) return null
  const prefix = STATUS_PREFIX[kind]
  const safe = items.map(item => redact(item))
  if (room === 1) {
    const cutCells = Math.max(1, scene.columns - INDENT - cellsOf(prefix) - GAP - cellsOf(CLOSE))
    return (
      <Box flexDirection="row" gap={GAP} paddingLeft={INDENT}>
        <Text wrap="truncate-end">{`${prefix}${clipCells(safe[0]!, cutCells)}`}</Text>
        <Button key="close" plain dimColor label={CLOSE} onPress={scene.press(pressClose)} />
      </Box>
    )
  }
  const capacity = Math.max(1, room - 1)
  const isTruncated = safe.length > capacity
  const limit = isTruncated && capacity >= 2 ? capacity - 1 : capacity
  const shown = safe.slice(0, limit)
  const hiddenCount = safe.length - shown.length
  const itemCells = Math.max(1, scene.columns - INDENT - cellsOf(prefix))
  const moreLine = hiddenCount > 0 ? <Text dimColor wrap="truncate-end">{`+${hiddenCount} more`}</Text> : null
  const closeButton = <Button key="close" plain dimColor label={CLOSE} onPress={scene.press(pressClose)} />
  return (
    <Box flexDirection="column" paddingLeft={INDENT}>
      {shown.map(item => (
        <Text wrap="truncate-end">
          {`${prefix}${clipCells(item, itemCells)}`}
        </Text>
      ))}
      {hiddenCount > 0 && capacity >= 2 && moreLine}
      {hiddenCount > 0 && capacity === 1 ? (
        <Box gap={GAP}>
          {moreLine}
          {closeButton}
        </Box>
      ) : (
        closeButton
      )}
    </Box>
  )
}

export function movesRow(table: Table, scene: Scene): RenderElement {
  const { Box, Text } = table
  const { columns } = scene
  const moves = movesIn(scene)
  const goal = goalIn(scene)
  const goalWords = goal !== '' && (
    <Text dimColor wrap="truncate-end">
      {`${GOAL_GLYPH} ${goal}`}
    </Text>
  )
  const isMoveOpen = (move: MoveView): boolean => scene.openRows !== 0 && isOpen(scene.drill, move.id, move.isPlan)
  if (columns < NARROW) {
    return (
      <Box key="moves" flexDirection="column">
        {moves.map(move => anchored(table, scene, `hover:move:${move.id}`, moveButton(table, scene, move, columns), isMoveOpen(move) ? [] : moveSummary(move, stepMarksOf(move))))}
        {goalWords}
      </Box>
    )
  }
  const needed = cellsNeeded(moves)
  const cellsFor = (words: string): number => Math.min(roomFor(words), Math.floor((columns * roomFor(words)) / needed) - GAP)
  const isGoalBeside = isBeside(goal, moves, columns)
  return (
    <Box key="moves" flexDirection="column">
      <Box gap={GAP} alignItems="flex-end">
        {moves.map(move => {
          const width = cellsFor(move.label)
          const marks = stepMarksOf(move)
          return (
            <Box key={scene.isTerminal ? undefined : `hover:move:${move.id}`} flexDirection="column" width={width}>
              {!scene.hideBar && bar(table, scene, marks, width)}
              {moveButton(table, scene, move, width)}
              {!isMoveOpen(move) && hoverCard(table, scene, moveSummary(move, marks))}
            </Box>
          )
        })}
        {isGoalBeside && goalWords}
      </Box>
      {!isGoalBeside && goalWords}
    </Box>
  )
}
