import type { RenderElement } from 'claude-code'

import { isClosed, isOpened, pressAllSteps, pressGroup, pressMove } from './drill'
import { movesOf, stepMarksOf } from './moves'
import type { MoveView } from './moves'
import { rowsOf } from './ribbon'
import type { StepRow } from './ribbon'
import { CARD_FILL, GAP_CELLS } from './scene'
import type { Scene, Table } from './scene'
import { DONE_COLOR, NEEDS_PERSON, hasContent, standingOf, stepsOf } from './view'
import type { Mark, Standing } from './view'

type Look = { glyph: string; bar: string; ink: string }

const BAR_ROWS = 0.3
const LABEL_ROOM = 4
const FEWEST_LABEL_CELLS = 14
const STEP_CELLS = 19
const EDGE_CELLS = 0.4
const PANEL_INDENT = 2
const CARD_PADDING = 1
const SEGMENT_GAP = 0.25
const MOST_GAPPED_SEGMENTS = 12
const MARKS: Record<Mark, Look> = {
  done: { glyph: '✓', bar: DONE_COLOR, ink: DONE_COLOR },
  now: { glyph: '▶', bar: 'text', ink: 'text' },
  planned: { glyph: '○', bar: '#80808055', ink: 'inactive' },
}
function standingWord({ Button, Text }: Table, scene: Scene, standing: Standing): RenderElement {
  const words = (
    <Text color={standing.tone} weight="bold">
      {standing.word}
    </Text>
  )
  if (standing.word !== NEEDS_PERSON) return words
  return (
    <Button key="needs" plain label={`${standing.word}: ${scene.journal.question}`} onPress={scene.press(pressGroup({ kind: 'asked', id: '' }))}>
      {words}
    </Button>
  )
}

function header(table: Table, scene: Scene): RenderElement {
  const { Box, Button, Text } = table
  const standing = standingOf(scene.journal, scene.isWorking)
  return (
    <Box gap={GAP_CELLS} alignItems="center">
      {standing.word !== '' && <Box flexShrink={0}>{standingWord(table, scene, standing)}</Box>}
      <Box flexGrow={1} flexShrink={1} minWidth={0}>
        <Text size="title" weight="bold" wrap="truncate-end" maxLines={1}>
          {standing.now}
        </Text>
      </Box>
      {!isClosed(scene.drill) && (
        <Box flexShrink={0} gap={GAP_CELLS}>
          <Button key="all-steps" plain dimColor label="Close" onPress={scene.press(pressAllSteps)}>
            <Text dimColor>✕</Text>
          </Button>
        </Box>
      )}
    </Box>
  )
}

function moveBox({ Box, Button, Svg, Text }: Table, scene: Scene, move: MoveView, width: number): RenderElement {
  const { glyph, ink } = MARKS[move.mark]
  const segments = stepMarksOf(move)
  const press = scene.press(pressMove(move.id))
  const isOpen = scene.drill.moveId === move.id
  if (!Svg) return <Button key={`move:${move.id}`} plain label={`${glyph} ${move.label}`} dimColor={move.mark === 'planned'} onPress={press} />
  return (
    <Button key={`move:${move.id}`} plain label={move.label} onPress={press}>
      <Box flexDirection="column" width={width} overflow="hidden" {...(isOpen ? { backgroundColor: CARD_FILL } : {})}>
        <Box width={width} gap={segments.length > MOST_GAPPED_SEGMENTS ? 0 : SEGMENT_GAP}>
          {segments.map(mark => (
            <Box flexGrow={1} flexShrink={1} minWidth={0} height={BAR_ROWS} backgroundColor={MARKS[mark].bar} />
          ))}
        </Box>
        <Box gap={GAP_CELLS / 2} paddingX={GAP_CELLS / 2}>
          <Text color={ink}>{glyph}</Text>
          <Text weight={move.mark === 'now' || isOpen ? 'bold' : 'regular'} dimColor={move.mark !== 'now' && !isOpen} wrap="truncate-end">
            {move.label}
          </Text>
        </Box>
      </Box>
    </Button>
  )
}

function route(table: Table, scene: Scene): RenderElement {
  const { Box } = table
  const moves = movesOf(scene.journal, scene.isWorking)
  const roomFor = (words: string): number => Math.max(FEWEST_LABEL_CELLS, words.length) + LABEL_ROOM
  const needed = moves.reduce((sum, move) => sum + roomFor(move.label), 0)
  const cellsFor = (words: string): number => Math.floor(((scene.columns - GAP_CELLS * moves.length) * roomFor(words)) / needed)
  return (
    <Box gap={GAP_CELLS} alignItems="flex-start" flexWrap={table.Svg ? 'nowrap' : 'wrap'}>
      {moves.map(move => moveBox(table, scene, move, cellsFor(move.label)))}
    </Box>
  )
}

function stepName({ Box, Button, Svg, Text }: Table, scene: Scene, { step, mark }: StepRow): RenderElement {
  const { glyph, ink } = MARKS[mark]
  const press = scene.press(pressGroup({ kind: 'step', id: step.id }))
  const isOpen = isOpened(scene.drill, { kind: 'step', id: step.id })
  if (!Svg) return <Button key={`step:${step.id}`} plain label={`${glyph} ${step.short}`} dimColor={mark === 'planned'} onPress={press} />
  return (
    <Button key={`step:${step.id}`} plain label={step.title} onPress={press}>
      <Box width={STEP_CELLS} gap={GAP_CELLS / 2} flexShrink={0} overflow="hidden">
        <Text color={ink}>{glyph}</Text>
        <Text weight={mark === 'now' || isOpen ? 'bold' : 'regular'} dimColor={mark === 'planned'} wrap="truncate-end">
          {step.short}
        </Text>
      </Box>
    </Button>
  )
}

function edged({ Box, Svg }: Table, color: string, content: RenderElement): RenderElement {
  if (!Svg) return <Box paddingLeft={PANEL_INDENT}>{content}</Box>
  return (
    <Box gap={GAP_CELLS}>
      <Box width={EDGE_CELLS} flexShrink={0} backgroundColor={color} />
      <Box flexGrow={1} flexShrink={1} minWidth={0}>{content}</Box>
    </Box>
  )
}

function detail(table: Table, scene: Scene): RenderElement | null {
  const { Text } = table
  const { journal, drill } = scene
  const kind = drill.group?.kind
  if (kind === 'asked') return edged(table, 'warning', <Text wrap="wrap">{journal.question || 'Nothing'}</Text>)
  const step = stepsOf(journal).find(each => kind === 'step' && each.id === drill.group?.id)
  return step ? <Text weight="bold" wrap="truncate-end">{step.title}</Text> : null
}

const openedStepId = ({ drill }: Scene): string => (drill.group?.kind === 'step' ? drill.group.id : '')

function moveSteps(table: Table, scene: Scene): RenderElement | null {
  const { Box, Text } = table
  const move = movesOf(scene.journal, scene.isWorking).find(each => each.id === scene.drill.moveId)
  if (!move) return null
  const { begun, ahead } = rowsOf(move.steps, scene.isWorking)
  const openedId = openedStepId(scene)
  const isIn = (rows: readonly StepRow[]): boolean => rows.some(row => row.step.id === openedId)
  const panel = <Box paddingLeft={table.Svg ? STEP_CELLS + GAP_CELLS : PANEL_INDENT}>{detail(table, scene)}</Box>
  const stepRow = (row: StepRow): RenderElement => (
    <Box flexDirection="column" gap={GAP_CELLS / 2}>
      <Box gap={GAP_CELLS} alignItems="center">
        {stepName(table, scene, row)}
      </Box>
      {row.step.id === openedId && panel}
    </Box>
  )
  return (
    <Box flexDirection="column" gap={GAP_CELLS / 2} {...(table.Svg ? { backgroundColor: CARD_FILL, padding: CARD_PADDING } : {})}>
      {begun.map(stepRow)}
      {ahead.length > 0 && (
        <Box gap={GAP_CELLS} flexWrap="wrap">
          {ahead.map(row => stepName(table, scene, row))}
        </Box>
      )}
      {isIn(ahead) && panel}
      {move.steps.length === 0 && <Text dimColor>Nothing yet</Text>}
    </Box>
  )
}

export function drawMap(table: Table, scene: Scene): RenderElement {
  const { Box } = table
  const { journal, drill, isWorking } = scene
  const isInMove = drill.moveId !== '' && drill.group?.kind === 'step'
  return (
    <Box flexDirection="column" gap={GAP_CELLS / 2}>
      {header(table, scene)}
      {hasContent(journal, isWorking) && route(table, scene)}
      {drill.moveId !== '' && moveSteps(table, scene)}
      {!isInMove && detail(table, scene)}
    </Box>
  )
}
