import type { Elements, RenderElement } from 'claude-code'

const GAP_CELLS = 1

export const drawMap = ({ Box, Text }: Pick<Elements['terminal'], 'Box' | 'Text'>): RenderElement => (
  <Box flexDirection="column" gap={GAP_CELLS / 2}>
    <Text size="title" weight="bold" wrap="truncate-end" maxLines={1}>
      Reading your request
    </Text>
  </Box>
)
