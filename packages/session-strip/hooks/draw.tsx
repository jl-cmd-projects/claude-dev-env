import type { Elements, RenderElement } from 'claude-code'

import type { Drill, Journal } from '../types'
import { isOpen, pageSize, pressClose, pressMove, showMore, shownOf } from './drill.ts'
import type { Shown } from './drill.ts'
import { movesOf, stepMarksOf } from './moves.ts'
import type { MoveView } from './moves.ts'
import { clip } from './text.ts'
import { doingOf, goalOf } from './view.ts'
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
const FIRST_WIDE_CHARACTER = '\u2e80'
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

function marked({ Box, Text }: Table, gap: number, { glyph, ink }: Sign, name: RenderElement): RenderElement {
  return (
    <Box gap={gap}>
      <Text color={ink}>{glyph}</Text>
      {name}
    </Box>
  )
}

const nameOf = (words: string, width: number, isShown: boolean): string => `${clip(words, width - LABEL_ROOM)}${isShown ? ` ${OPEN_GLYPH}` : ''}`

function moveButton(table: Table, scene: Scene, move: MoveView, width: number): RenderElement {
  const { Button } = table
  const { drill, isTerminal, press, openRows } = scene
  const label = nameOf(move.label, width, openRows !== 0 && isOpen(drill, move.id))
  return marked(table, isTerminal ? GAP : 0, MARKS[move.mark], <Button key={`move:${move.id}`} plain label={label} dimColor={move.mark === 'planned'} onPress={press(pressMove(move.id))} />)
}

const cellsOf = (word: string): number => [...word].reduce((sum, each) => sum + (each >= FIRST_WIDE_CHARACTER ? 2 : 1), 0)

function rowsAt(words: string, width: number): number {
  let rows = 1
  let used = 0
  for (const word of words.split(/\s+/).filter(Boolean)) {
    const size = cellsOf(word)
    const joined = used === 0 ? size : used + 1 + size
    if (joined <= width) used = joined
    else {
      rows += (used === 0 ? 0 : 1) + Math.ceil(size / width) - 1
      used = size % width || width
    }
  }
  return rows
}

const heightOf = (steps: readonly StepView[], width: number): number => steps.reduce((sum, step) => sum + rowsAt(step.title, width), 0)

type Fitting = Shown & { isCut: boolean }

function fitting(steps: readonly StepView[], pages: number, rows: number, width: number): Fitting {
  const paged = shownOf(steps, pages)
  const around = Number(paged.hasEarlier) + Number(paged.hasLater) + 1
  if (heightOf(paged.steps, width) + around <= rows) return { ...paged, isCut: false }
  const bare = { hasEarlier: false, hasLater: false }
  for (let most = Math.min(pageSize(pages), steps.length); most > 0; most -= 1) {
    const fewer = shownOf(steps, pages, most)
    if (heightOf(fewer.steps, width) + 1 <= rows) return { ...fewer, ...bare, isCut: false }
  }
  return { ...shownOf(steps, pages, 1), ...bare, isCut: steps.length > 0 }
}

export function openMove(table: Table, scene: Scene): RenderElement | null {
  const { Box, Button, Text } = table
  const { columns, drill, press, openRows = Infinity } = scene
  const move = movesIn(scene).find(each => isOpen(drill, each.id))
  if (!move || openRows < 1) return null
  const marks = stepMarksOf(move)
  const { steps, hasEarlier, hasLater, isCut } = fitting(move.steps, drill.pages, openRows, columns - INDENT - MARK_CELLS)
  const isOneRow = openRows === 1
  return (
    <Box flexDirection={isOneRow ? 'row' : 'column'} gap={isOneRow ? GAP : 0} paddingLeft={INDENT}>
      {hasEarlier && <Button key="earlier:steps" plain dimColor label="Earlier" onPress={press(showMore)} />}
      {steps.map(step => {
        const mark = marks[move.steps.indexOf(step)]!
        const title = (
          <Text dimColor={mark === 'planned'} wrap={isCut || isOneRow ? 'truncate-end' : 'wrap'}>
            {step.title}
          </Text>
        )
        return marked(table, GAP, MARKS[mark], title)
      })}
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
