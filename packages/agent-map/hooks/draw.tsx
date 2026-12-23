import type { RenderElement } from 'claude-code'

import { pressGroup } from './drill'
import { GAP_CELLS } from './scene'
import type { Scene, Table } from './scene'
import { NEEDS_PERSON, standingOf } from './view'
import type { Standing } from './view'

const EDGE_CELLS = 0.4
const PANEL_INDENT = 2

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
  const standing = standingOf(scene.journal)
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
  return (
    <Box flexDirection="column" gap={GAP_CELLS / 2}>
      {header(table, scene)}
      {detail(table, scene)}
    </Box>
  )
}
