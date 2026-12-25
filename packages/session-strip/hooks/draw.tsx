import type { Elements, RenderElement } from 'claude-code'

import type { Action, ActionOutcome, Drill, Journal } from '../types'
import { isOpen, pageSize, pressAction, pressClose, pressMove, shiftBy, showMore, shownOf } from './drill.ts'
import type { Shown } from './drill.ts'
import { finishedMoves, movesOf, stepMarksOf } from './moves.ts'
import type { MoveView } from './moves.ts'
import { DOTS_SHOWN, newest } from './ribbon.ts'
import { rowsWanted } from './strip.ts'
import { cellsOf, clipCells } from './text.ts'
import { doingOf, glyphOf, goalOf } from './view.ts'
import type { Mark, StepView } from './view.ts'

export type Table = Pick<Elements['terminal'], 'Box' | 'Button' | 'Text'>
export type Press = (next: (drill: Drill) => Drill) => () => Promise<unknown>
export type Scene = { journal: Journal; drill: Drill; isWorking: boolean; isDone: boolean; columns: number; isTerminal: boolean; press: Press; openRows?: number }
type Sign = { glyph: string; ink: string }

const GAP = 1
const GOAL_GLYPH = '⚑'
const OPEN_GLYPH = '▾'
const INDENT = 2
const MARK_CELLS = 2
const WIDEST_TITLE = 0.5
const TITLE_GAP = 2
const DOT_WIDTH = 5
const SHORT_TITLE_CELLS = 20
const LABEL_ROOM = 4
const FEWEST_LABEL_CELLS = 14
const NARROW = 72
const CELLS_PER_GAPPED_SEGMENT = 2
const BAR_HEIGHT = 0.3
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

const movesIn = ({ journal, isWorking, isDone }: Scene): MoveView[] => (isDone ? finishedMoves(journal) : movesOf(journal, isWorking))

function goalIn({ journal }: Scene): string {
  const goal = goalOf(journal)
  return goal === doingOf(journal) ? '' : goal
}

const roomFor = (words: string): number => Math.max(FEWEST_LABEL_CELLS, cellsOf(words)) + LABEL_ROOM
const cellsNeeded = (moves: readonly MoveView[]): number => moves.reduce((sum, move) => sum + roomFor(move.label) + GAP, 0)
const isBeside = (goal: string, moves: readonly MoveView[], columns: number): boolean => cellsNeeded(moves) + roomFor(goal) <= columns

export function rowsOf(scene: Scene): number {
  const moves = movesIn(scene)
  const goal = goalIn(scene)
  if (scene.columns < NARROW) return moves.length + (goal ? 1 : 0)
  return goal && !isBeside(goal, moves, scene.columns) ? 3 : 2
}

function bar({ Box }: Table, { isTerminal }: Scene, marks: readonly Mark[], width: number): RenderElement {
  const height = isTerminal ? 1 : BAR_HEIGHT
  const gap = marks.length * CELLS_PER_GAPPED_SEGMENT <= width ? GAP : 0
  const track = isTerminal ? 'userMessageBackground' : 'promptBorder'
  return (
    <Box width={width} height={height}>
      {marks.map(mark => (
        <Box width={`${Math.floor(100 / marks.length)}%`} paddingRight={gap}>
          <Box width="100%" height={height} backgroundColor={mark === 'planned' ? track : MARKS[mark].ink} />
        </Box>
      ))}
    </Box>
  )
}

function marked({ Box, Text }: Table, gap: number, { glyph, ink }: Sign, name: RenderElement): RenderElement {
  return (
    <Box gap={gap}>
      <Text color={ink}>{glyph}</Text>
      {name}
    </Box>
  )
}

const nameOf = (words: string, width: number, isShown: boolean): string => `${clipCells(words, width - LABEL_ROOM)}${isShown ? ` ${OPEN_GLYPH}` : ''}`

function moveButton(table: Table, scene: Scene, move: MoveView, width: number): RenderElement {
  const { Button } = table
  const { drill, isTerminal, press, openRows } = scene
  const label = nameOf(move.label, width, openRows !== 0 && isOpen(drill, move.id, move.label))
  return marked(table, isTerminal ? GAP : 0, MARKS[move.mark], <Button key={`move:${move.id}`} plain label={label} dimColor={move.mark === 'planned'} onPress={press(pressMove(move.id, move.label))} />)
}

const inWords = (action: Action): string => [action.label, OUTCOMES[action.outcome].word].filter(Boolean).join(' ')

const heightOf = (steps: readonly StepView[], width: number): number => steps.reduce((sum, step) => sum + rowsWanted({ text: step.title, tone: 'step' }, width), 0)

type Fitting = Shown & { isCut: boolean; isConstrained: boolean }

function fitting(steps: readonly StepView[], drill: Drill, rows: number, width: number): Fitting {
  const { pages, shift = 0 } = drill
  const paged = shownOf(steps, pages, pageSize(pages), shift)
  const around = Number(paged.hasEarlier) + Number(paged.hasLater) + 1
  if (heightOf(paged.steps, width) + around <= rows) return { ...paged, isCut: false, isConstrained: false }
  const limit = Math.min(pageSize(pages), steps.length)
  for (let most = limit; most > 0; most -= 1) {
    const fewer = shownOf(steps, pages, most, shift)
    const nav = Number(fewer.hasEarlier) + Number(fewer.hasLater) + 1
    if (heightOf(fewer.steps, width) + nav <= rows) return { ...fewer, isCut: false, isConstrained: true }
  }
  const bare = { hasEarlier: false, hasLater: false }
  for (let most = limit; most > 0; most -= 1) {
    const fewer = shownOf(steps, pages, most, shift)
    if (heightOf(fewer.steps, width) + 1 <= rows) return { ...fewer, ...bare, isCut: false, isConstrained: true }
  }
  return { ...shownOf(steps, pages, 1, shift), ...bare, isCut: steps.length > 0, isConstrained: true }
}

const dotsOn = ({ actions }: StepView, most: number, { actionId }: Drill): readonly Action[] => newest(actions, most, action => action.id === actionId)

type Dotted = { titleCells: number; most: number; wordsWrap: 'wrap' | 'truncate-end' }

function dotted(scene: Scene, { steps, hasEarlier, hasLater }: Shown): Dotted | null {
  const { columns, drill, isTerminal, openRows = Infinity } = scene
  if (!steps.some(step => step.actions.length > 0)) return null
  const longest = Math.max(...steps.map(step => step.title.length)) + LABEL_ROOM
  const besideOneDot = columns - INDENT - TITLE_GAP - DOT_WIDTH
  const widest = Math.max(Math.floor(columns * WIDEST_TITLE), Math.min(SHORT_TITLE_CELLS, besideOneDot))
  const titleCells = Math.min(longest, widest)
  const dotCells = columns - INDENT - titleCells - TITLE_GAP
  const perRow = Math.max(1, Math.floor((dotCells + GAP) / ((isTerminal ? 1 : DOT_WIDTH) + GAP)))
  const dotHeight = isTerminal ? 1 : 1 + BAR_HEIGHT
  const around = Number(hasEarlier) + Number(hasLater) + 1
  const pressed = steps.flatMap(step => step.actions).find(action => action.id === drill.actionId)
  const wordRows = pressed ? rowsWanted({ text: inWords(pressed), tone: 'step' }, columns - INDENT - INDENT - MARK_CELLS) : 0
  for (const most of [DOTS_SHOWN, Math.min(DOTS_SHOWN, perRow)]) {
    const taken = steps.reduce((sum, step) => sum + Math.max(rowsWanted({ text: step.title, tone: 'step' }, titleCells - MARK_CELLS), Math.ceil(dotsOn(step, most, drill).length / perRow) * dotHeight), around)
    if (taken + 1 <= openRows) return { titleCells, most, wordsWrap: taken + wordRows <= openRows ? 'wrap' : 'truncate-end' }
  }
  return null
}

function dot({ Box, Button, Text }: Table, { drill, isTerminal, press }: Scene, action: Action): RenderElement {
  const glyph = glyphOf(action)
  const { ink } = OUTCOMES[action.outcome]
  const isLit = drill.actionId === action.id
  const isFaded = Boolean(drill.actionId) && !isLit
  const button = (
    <Button key={`dot:${action.id}`} plain label={glyph} dimColor={isFaded} onPress={press(pressAction(action.id))}>
      <Text color={isTerminal ? ink : undefined} bold={isLit} dimColor={isFaded}>
        {glyph}
      </Text>
    </Button>
  )
  if (isTerminal) return button
  return (
    <Box flexDirection="column" width={DOT_WIDTH} flexShrink={0} alignItems="center">
      {button}
      <Box width="100%" height={BAR_HEIGHT} backgroundColor={isFaded ? 'promptBorder' : ink} />
    </Box>
  )
}

function stepRow(table: Table, scene: Scene, step: StepView, title: RenderElement, mark: Mark, dots: Dotted): RenderElement {
  const { Box, Text } = table
  const { drill } = scene
  const pressed = step.actions.find(action => action.id === drill.actionId)
  return (
    <Box flexDirection="column">
      <Box gap={TITLE_GAP}>
        <Box width={dots.titleCells} flexShrink={0}>
          {marked(table, GAP, MARKS[mark], title)}
        </Box>
        <Box flexGrow={1} flexShrink={1} minWidth={0} flexWrap="wrap" columnGap={GAP}>
          {dotsOn(step, dots.most, drill).map(action => dot(table, scene, action))}
        </Box>
      </Box>
      {pressed && (
        <Box paddingLeft={INDENT}>{marked(table, GAP, OUTCOMES[pressed.outcome], <Text wrap={dots.wordsWrap}>{inWords(pressed)}</Text>)}</Box>
      )}
    </Box>
  )
}

export function openMove(table: Table, scene: Scene): RenderElement | null {
  const { Box, Button, Text } = table
  const { columns, drill, press, openRows = Infinity } = scene
  const move = movesIn(scene).find(each => isOpen(drill, each.id, each.label))
  if (!move || openRows < 1) return null
  const marks = stepMarksOf(move)
  const shown = fitting(move.steps, drill, openRows, columns - INDENT - MARK_CELLS)
  const { steps, hasEarlier, hasLater, isCut, isConstrained } = shown
  const isOneRow = openRows === 1
  const stepJump = Math.max(1, steps.length)
  const dots = dotted(scene, shown)
  return (
    <Box flexDirection={isOneRow ? 'row' : 'column'} gap={isOneRow ? GAP : 0} paddingLeft={INDENT}>
      {hasEarlier && <Button key="earlier:steps" plain dimColor label="Earlier" onPress={press(isConstrained ? shiftBy(-stepJump) : showMore)} />}
      {steps.map(step => {
        const mark = marks[move.steps.indexOf(step)]!
        const title = (
          <Text dimColor={mark === 'planned'} wrap={isCut || isOneRow ? 'truncate-end' : 'wrap'}>
            {step.title}
          </Text>
        )
        return dots ? stepRow(table, scene, step, title, mark, dots) : marked(table, GAP, MARKS[mark], title)
      })}
      {steps.length === 0 && <Text dimColor>Nothing yet</Text>}
      {hasLater && <Button key="later:steps" plain dimColor label="Later" onPress={press(isConstrained ? shiftBy(stepJump) : showMore)} />}
      <Button key="close" plain dimColor label="✕ Close" onPress={press(pressClose)} />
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
  if (columns < NARROW) {
    return (
      <Box key="moves" flexDirection="column">
        {moves.map(move => moveButton(table, scene, move, columns))}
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
          return (
            <Box flexDirection="column" width={width}>
              {bar(table, scene, stepMarksOf(move), width)}
              {moveButton(table, scene, move, width)}
            </Box>
          )
        })}
        {isGoalBeside && goalWords}
      </Box>
      {!isGoalBeside && goalWords}
    </Box>
  )
}
