import type { Elements, RenderElement } from 'claude-code'

import type { Action, ActionOutcome, Drill, Journal } from '../types'
import { isOpen, pressAction, pressClose, pressMove, showMore, shownOf } from './drill.ts'
import { movesOf, stepMarksOf } from './moves.ts'
import type { MoveView } from './moves.ts'
import { DOTS_SHOWN, newest } from './ribbon.ts'
import { unwrapped } from './strip.ts'
import { clip } from './text.ts'
import { doingOf, glyphOf, goalOf } from './view.ts'
import type { Mark, StepView } from './view.ts'

export type Table = Pick<Elements['terminal'], 'Box' | 'Button' | 'Text'>
export type Press = (next: (drill: Drill) => Drill) => () => Promise<unknown>
export type Scene = { journal: Journal; drill: Drill; isWorking: boolean; isDone: boolean; columns: number; isTerminal: boolean; press: Press }
type Sign = { glyph: string; ink: string }

const GAP = 1
const GOAL_GLYPH = '⚑'
const OPEN_GLYPH = '▾'
const INDENT = 2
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

const movesIn = ({ journal, isWorking, isDone }: Scene): MoveView[] =>
  movesOf(journal, isWorking).map(move => (isDone ? { ...move, mark: 'done' } : move))

function goalIn({ journal }: Scene): string {
  const goal = unwrapped(goalOf(journal))
  return goal === unwrapped(doingOf(journal)) ? '' : goal
}

const roomFor = (words: string): number => Math.max(FEWEST_LABEL_CELLS, words.length) + LABEL_ROOM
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

const nameOf = (words: string, width: number, isShown: boolean): string => `${clip(unwrapped(words), width - LABEL_ROOM)}${isShown ? ` ${OPEN_GLYPH}` : ''}`

function moveButton(table: Table, scene: Scene, move: MoveView, width: number): RenderElement {
  const { Button } = table
  const { drill, isTerminal, press } = scene
  const label = nameOf(move.label, width, isOpen(drill, move.id))
  return marked(table, isTerminal ? GAP : 0, MARKS[move.mark], <Button key={`move:${move.id}`} plain label={label} dimColor={move.mark === 'planned'} onPress={press(pressMove(move.id))} />)
}

const inWords = (action: Action): string => [unwrapped(action.label), OUTCOMES[action.outcome].word].filter(Boolean).join(' ')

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

function stepRow(table: Table, scene: Scene, step: StepView, mark: Mark, titleCells: number): RenderElement {
  const { Box, Text } = table
  const { drill } = scene
  const title = (
    <Text dimColor={mark === 'planned'} wrap="wrap">
      {unwrapped(step.title)}
    </Text>
  )
  const pressed = step.actions.find(action => action.id === drill.actionId)
  return (
    <Box flexDirection="column">
      <Box gap={TITLE_GAP}>
        <Box width={titleCells} flexShrink={0}>
          {marked(table, GAP, MARKS[mark], title)}
        </Box>
        <Box flexGrow={1} flexShrink={1} minWidth={0} flexWrap="wrap" columnGap={GAP}>
          {newest(step.actions, DOTS_SHOWN, action => action.id === drill.actionId).map(action => dot(table, scene, action))}
        </Box>
      </Box>
      {pressed && (
        <Box paddingLeft={INDENT}>{marked(table, GAP, OUTCOMES[pressed.outcome], <Text wrap="wrap">{inWords(pressed)}</Text>)}</Box>
      )}
    </Box>
  )
}

export function openMove(table: Table, scene: Scene): RenderElement | null {
  const { Box, Button, Text } = table
  const { drill, isWorking, isDone, press } = scene
  const move = movesIn(scene).find(each => isOpen(drill, each.id))
  if (!move) return null
  const markOf = (step: StepView): Mark => (isDone || step.status === 'completed' ? 'done' : isWorking && step.status === 'in_progress' ? 'now' : 'planned')
  const { steps, hasEarlier, hasLater } = shownOf(move.steps, drill.pages)
  const longest = Math.max(0, ...steps.map(step => unwrapped(step.title).length)) + LABEL_ROOM
  const besideOneDot = scene.columns - INDENT - TITLE_GAP - DOT_WIDTH
  const widest = Math.max(Math.floor(scene.columns * WIDEST_TITLE), Math.min(SHORT_TITLE_CELLS, besideOneDot))
  const titleCells = steps.some(step => step.actions.length > 0) ? Math.min(longest, widest) : longest
  return (
    <Box flexDirection="column" paddingLeft={INDENT}>
      {hasEarlier && <Button key="earlier:steps" plain dimColor label="Earlier" onPress={press(showMore)} />}
      {steps.map(step => stepRow(table, scene, step, markOf(step), titleCells))}
      {steps.length === 0 && <Text dimColor>Nothing yet</Text>}
      {hasLater && <Button key="later:steps" plain dimColor label="Later" onPress={press(showMore)} />}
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
        {moves.map(move => (
          <Box flexDirection="column" width={cellsFor(move.label)}>
            {bar(table, scene, stepMarksOf(move), cellsFor(move.label))}
            {moveButton(table, scene, move, cellsFor(move.label))}
          </Box>
        ))}
        {isGoalBeside && goalWords}
      </Box>
      {!isGoalBeside && goalWords}
    </Box>
  )
}
