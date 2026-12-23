import type { RenderElement } from 'claude-code'

import { pressGroup } from './drill'
import { movesOf, stepMarksOf } from './moves'
import type { MoveView } from './moves'
import { GAP_CELLS } from './scene'
import type { Scene, Table } from './scene'
import { DONE_COLOR, NEEDS_PERSON, hasContent, standingOf } from './view'
import type { Mark, Standing } from './view'

type Look = { glyph: string; bar: string; ink: string }

const BAR_ROWS = 0.3
const LABEL_ROOM = 4
const FEWEST_LABEL_CELLS = 14
const EDGE_CELLS = 0.4
const PANEL_INDENT = 2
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
  const { Box, Text } = table
  const standing = standingOf(scene.journal, scene.isWorking)
  return (
    <Box gap={GAP_CELLS} alignItems="center">
      {standing.word !== '' && <Box flexShrink={0}>{standingWord(table, scene, standing)}</Box>}
      <Box flexGrow={1} flexShrink={1} minWidth={0}>
        <Text size="title" weight="bold" wrap="truncate-end" maxLines={1}>
          {standing.now}
        </Text>
      </Box>
    </Box>
  )
}

function moveBox({ Box, Svg, Text }: Table, move: MoveView, width: number): RenderElement {
  const { glyph, ink } = MARKS[move.mark]
  const segments = stepMarksOf(move)
  if (!Svg) return <Text dimColor={move.mark === 'planned'}>{`${glyph} ${move.label}`}</Text>
  return (
    <Box flexDirection="column" width={width} overflow="hidden">
      <Box width={width} gap={segments.length > MOST_GAPPED_SEGMENTS ? 0 : SEGMENT_GAP}>
        {segments.map(mark => (
          <Box flexGrow={1} flexShrink={1} minWidth={0} height={BAR_ROWS} backgroundColor={MARKS[mark].bar} />
        ))}
      </Box>
      <Box gap={GAP_CELLS / 2} paddingX={GAP_CELLS / 2}>
        <Text color={ink}>{glyph}</Text>
        <Text weight={move.mark === 'now' ? 'bold' : 'regular'} dimColor={move.mark !== 'now'} wrap="truncate-end">
          {move.label}
        </Text>
      </Box>
    </Box>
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
      {moves.map(move => moveBox(table, move, cellsFor(move.label)))}
    </Box>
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
  if (scene.drill.group?.kind !== 'asked') return null
  return edged(table, 'warning', <Text wrap="wrap">{scene.journal.question || 'Nothing'}</Text>)
}

export function drawMap(table: Table, scene: Scene): RenderElement {
  const { Box } = table
  const { journal, isWorking } = scene
  return (
    <Box flexDirection="column" gap={GAP_CELLS / 2}>
      {header(table, scene)}
      {hasContent(journal, isWorking) && route(table, scene)}
      {detail(table, scene)}
    </Box>
  )
}
