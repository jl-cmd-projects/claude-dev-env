import type { Elements, RenderElement } from 'claude-code'

import type { Journal } from '../types'
import { movesOf, stepMarksOf } from './moves.ts'
import type { MoveView } from './moves.ts'
import { clip } from './text.ts'
import { doingOf, goalOf } from './view.ts'
import type { Mark } from './view.ts'

export type Table = Pick<Elements['terminal'], 'Box' | 'Text'>
export type Scene = { journal: Journal; isWorking: boolean; isDone: boolean; isUnfinished: boolean; columns: number; isTerminal: boolean }

const GAP = 1
const GOAL_GLYPH = '⚑'
const LABEL_ROOM = 4
const FEWEST_LABEL_CELLS = 14
const NARROW = 72
const CELLS_PER_GAPPED_SEGMENT = 2
const BAR_HEIGHT = 0.3
const MARKS: Record<Mark, { glyph: string; ink: string }> = {
  done: { glyph: '✓', ink: 'success' },
  now: { glyph: '▶', ink: 'suggestion' },
  planned: { glyph: '○', ink: 'inactive' },
}

const movesIn = ({ journal, isWorking, isDone, isUnfinished }: Scene): MoveView[] =>
  movesOf(journal, isWorking, isUnfinished).flatMap((move): MoveView[] => (!isDone ? [move] : move.steps.length > 0 ? [{ ...move, mark: 'done' }] : []))

function goalIn({ journal }: Scene): string {
  const goal = goalOf(journal)
  return goal === doingOf(journal) ? '' : goal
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

function moveName({ Box, Text }: Table, move: MoveView, width: number): RenderElement {
  const { glyph, ink } = MARKS[move.mark]
  return (
    <Box gap={GAP}>
      <Text color={ink}>{glyph}</Text>
      <Text dimColor={move.mark === 'planned'}>{clip(move.label, width - LABEL_ROOM)}</Text>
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
        {moves.map(move => moveName(table, move, columns))}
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
            {moveName(table, move, cellsFor(move.label))}
          </Box>
        ))}
        {isGoalBeside && goalWords}
      </Box>
      {!isGoalBeside && goalWords}
    </Box>
  )
}
