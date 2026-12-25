import type { Elements, RenderElement } from 'claude-code'

import type { Action, ActionOutcome, Drill, Journal } from '../types'
import { ROWS_PER_PAGE, foldRun, isOpen, pressAction, pressClose, pressMove, pressPart, pressRun, pressStep, showMore, showOlder, shownOf } from './drill.ts'
import { movesOf, stepMarksOf } from './moves.ts'
import type { MoveView } from './moves.ts'
import { DOTS_PER_PAGE, LONG_RUN, newest, partsOf, runsOf } from './ribbon.ts'
import { unwrapped } from './strip.ts'
import { clip } from './text.ts'
import { doingOf, glyphOf, goalOf } from './view.ts'
import type { Mark, StepView } from './view.ts'

export type Table = Pick<Elements['terminal'], 'Box' | 'Button' | 'Text'>
export type Press = (next: (drill: Drill) => Drill) => () => Promise<unknown>
export type Scene = { journal: Journal; drill: Drill; isWorking: boolean; isDone: boolean; columns: number; isTerminal: boolean; press: Press }
type Sign = { glyph: string; ink: string }
type Focus = 'none' | 'lit' | 'faded'

const GAP = 1
const GOAL_GLYPH = '⚑'
const OPEN_GLYPH = '▾'
const INDENT = 2
const WIDEST_TITLE = 0.5
const TITLE_GAP = 2
const DOT_WIDTH = 5
const EARLIER = 'Earlier'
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

const trackOf = ({ isTerminal }: Scene): string => (isTerminal ? 'userMessageBackground' : 'promptBorder')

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

const nameOf = (words: string, width: number, isShown: boolean): string => `${clip(unwrapped(words), width - LABEL_ROOM)}${isShown ? ` ${OPEN_GLYPH}` : ''}`

function moveButton(table: Table, scene: Scene, move: MoveView, width: number): RenderElement {
  const { Button } = table
  const { drill, isTerminal, press } = scene
  const label = nameOf(move.label, width, isOpen(drill, move.id))
  return marked(table, isTerminal ? GAP : 0, MARKS[move.mark], <Button key={`move:${move.id}`} plain label={label} dimColor={move.mark === 'planned'} onPress={press(pressMove(move.id))} />)
}

function stepName(table: Table, scene: Scene, step: StepView, mark: Mark): RenderElement {
  const { Button } = table
  const { drill, isTerminal, press } = scene
  const label = `${unwrapped(step.title)}${drill.stepId === step.id ? ` ${OPEN_GLYPH}` : ''}`
  return marked(table, isTerminal ? GAP : 0, MARKS[mark], <Button key={`step:${step.id}`} plain label={label} dimColor={mark === 'planned'} onPress={press(pressStep(step.id))} />)
}

const withOutcome = (words: string, outcome: ActionOutcome): string => [unwrapped(words), OUTCOMES[outcome].word].filter(Boolean).join(' ')
const inWords = (action: Action): string => withOutcome(action.label, action.outcome)
const outcomeOfAll = (actions: readonly Action[]): ActionOutcome => (actions.some(action => action.outcome === 'running') ? 'running' : (actions.at(-1)?.outcome ?? 'passed'))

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

function underlined({ Box }: Table, scene: Scene, actions: readonly Action[], button: RenderElement): RenderElement {
  if (scene.isTerminal) return button
  const color = focusOf(scene, actions) === 'faded' ? trackOf(scene) : OUTCOMES[outcomeOfAll(actions)].ink
  return (
    <Box flexDirection="column" width={DOT_WIDTH} flexShrink={0} alignItems="center">
      {button}
      <Box width="100%" height={BAR_HEIGHT} backgroundColor={color} />
    </Box>
  )
}

function dot(table: Table, scene: Scene, action: Action): RenderElement {
  const { Button } = table
  const glyph = glyphOf(action)
  return underlined(
    table,
    scene,
    [action],
    <Button key={`dot:${action.id}`} plain label={glyph} dimColor={focusOf(scene, [action]) === 'faded'} onPress={scene.press(pressAction(action.id))}>
      {face(table, scene, glyph, [action])}
    </Button>,
  )
}

function stack(table: Table, scene: Scene, first: Action, held: readonly Action[]): RenderElement {
  const { Button } = table
  const glyph = `${glyphOf(first)}…`
  return underlined(
    table,
    scene,
    held,
    <Button key={`run:${first.id}`} plain label={glyph} dimColor={focusOf(scene, held) === 'faded'} onPress={scene.press(pressRun(first.id))}>
      {face(table, scene, glyph, held)}
    </Button>,
  )
}

function ribbon(table: Table, scene: Scene, step: StepView): RenderElement {
  const { Box, Button } = table
  const { drill, press } = scene
  const recent = newest(step.actions, DOTS_PER_PAGE * drill.dotPages, action => action.id === drill.actionId)
  const runs = runsOf(step.actions).filter(held => held.some(action => recent.includes(action)))
  return (
    <Box flexGrow={1} flexShrink={1} minWidth={0} flexWrap="wrap" columnGap={GAP}>
      {runs[0]?.[0] !== step.actions[0] && <Button key={`earlier:${step.id}`} plain dimColor label={EARLIER} onPress={press(showOlder)} />}
      {runs.flatMap(held => {
        const [first] = held
        if (!first) return []
        const dots = held.map(action => dot(table, scene, action))
        if (held.length < LONG_RUN) return dots
        const ids = held.map(action => action.id)
        const isUnfolded = ids.includes(drill.runId) || ids.includes(drill.actionId)
        if (!isUnfolded) return [stack(table, scene, first, held)]
        return [...dots, <Button key={`fold:${first.id}`} plain dimColor label="Fold" onPress={press(foldRun(ids))} />]
      })}
    </Box>
  )
}

function stepDetail(table: Table, scene: Scene, step: StepView): RenderElement {
  const { Box, Button, Text } = table
  const { drill, isTerminal, press } = scene
  const gap = isTerminal ? GAP : 0
  const parts = partsOf(step.actions)
  const shown = newest(parts, ROWS_PER_PAGE * drill.dotPages, part => part.id === drill.partId)
  const learned = unwrapped(step.learned)
  return (
    <Box flexDirection="column" paddingLeft={INDENT}>
      <Text bold wrap="wrap">
        {unwrapped(step.title)}
      </Text>
      {learned !== '' && <Text wrap="wrap">{`Learned: ${learned}`}</Text>}
      {parts.length === 0 && <Text dimColor>Nothing yet</Text>}
      {shown.length < parts.length && <Button key={`earlier:parts:${step.id}`} plain dimColor label={EARLIER} onPress={press(showOlder)} />}
      {shown.map(part => {
        const [first] = part.actions
        if (!first) return null
        const isAlone = part.actions.length === 1
        const isShown = !isAlone && drill.partId === part.id
        const outcome = outcomeOfAll(part.actions)
        const label = `${withOutcome(isAlone ? first.label : part.label, outcome)}${isShown ? ` ${OPEN_GLYPH}` : ''}`
        const recent = newest(part.actions, ROWS_PER_PAGE * drill.dotPages, action => action.id === drill.actionId)
        return (
          <Box flexDirection="column">
            {marked(table, gap, OUTCOMES[outcome], <Button key={`part:${part.id}`} plain label={label} onPress={press(isAlone ? pressAction(first.id) : pressPart(part.id))} />)}
            {isShown && (
              <Box flexDirection="column" paddingLeft={INDENT}>
                {recent.length < part.actions.length && <Button key={`earlier:${part.id}`} plain dimColor label={EARLIER} onPress={press(showOlder)} />}
                {recent.map(action => marked(table, gap, OUTCOMES[action.outcome], <Button key={`action:${action.id}`} plain label={inWords(action)} onPress={press(pressAction(action.id))} />))}
              </Box>
            )}
          </Box>
        )
      })}
    </Box>
  )
}

function stepRow(table: Table, scene: Scene, step: StepView, mark: Mark, titleCells: number): RenderElement {
  const { Box, Text } = table
  const pressed = step.actions.find(action => action.id === scene.drill.actionId)
  return (
    <Box flexDirection="column">
      <Box gap={TITLE_GAP}>
        <Box width={titleCells} flexShrink={0}>
          {stepName(table, scene, step, mark)}
        </Box>
        {ribbon(table, scene, step)}
      </Box>
      {pressed && (
        <Box paddingLeft={INDENT}>{marked(table, GAP, OUTCOMES[pressed.outcome], <Text wrap="wrap">{inWords(pressed)}</Text>)}</Box>
      )}
      {scene.drill.stepId === step.id && stepDetail(table, scene, step)}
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
  const besideOneDot = scene.columns - INDENT - TITLE_GAP - EARLIER.length
  const widest = Math.max(Math.floor(scene.columns * WIDEST_TITLE), Math.min(SHORT_TITLE_CELLS, besideOneDot))
  const titleCells = steps.some(step => step.actions.length > 0) ? Math.min(longest, widest) : longest
  const isLitDrawn = steps.some(step => step.actions.some(action => action.id === drill.actionId))
  const drawn = { ...scene, drill: { ...drill, actionId: isLitDrawn ? drill.actionId : '' } }
  return (
    <Box flexDirection="column" paddingLeft={INDENT}>
      {hasEarlier && <Button key="earlier:steps" plain dimColor label={EARLIER} onPress={press(showMore)} />}
      {steps.map(step => stepRow(table, drawn, step, markOf(step), titleCells))}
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
