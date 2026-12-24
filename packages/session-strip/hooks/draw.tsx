import type { RenderElement } from 'claude-code'

import type { Action } from '../types'
import { BEADS_PER_PAGE, LONG_RUN, ROWS_PER_PAGE, TILES_PER_PAGE, groupOf, isClosed, isOpened, newest, pressAction, pressClose, pressFold, pressGroup, pressMark, pressMove, pressPart, pressRun, showEarlier } from './drill.ts'
import type { GroupView } from './drill.ts'
import { movesOf } from './moves.ts'
import type { MoveView } from './moves.ts'
import { ICON_SIZE, STACK_WIDTH, TILE_HEIGHT, colorOf, icon, stackTile, tile, tileWidth } from './pictures.ts'
import type { Focus } from './pictures.ts'
import { partsOf, rowsOf, runsOf, shortLabel } from './ribbon.ts'
import type { Part, Run, StepRow } from './ribbon.ts'
import { CARD_FILL, GAP_CELLS } from './scene.ts'
import type { Scene, Table } from './scene.ts'
import { FAILED, KINDS, gainOf, glyphOf, groupMark, stepMark, stepsOf } from './view.ts'
import type { Mark } from './view.ts'

type Look = { glyph: string; bar: string; ink: string; word: string }

const BAR_ROWS = 0.3
const GOAL_GLYPH = '⚑'
const LABEL_ROOM = 4
const FEWEST_LABEL_CELLS = 14
const FEWEST_CELLS_FOR_GOAL = 72
const STEP_CELLS = 28
const TILES_ACROSS = 3
const NARROWEST_TILE = 20
const EDGE_CELLS = 0.4
const PANEL_INDENT = 2
const CARD_PADDING = 1
const SEGMENT_GAP = 0.25
const MOST_GAPPED_SEGMENTS = 12
const MARKS: Record<Mark, Look> = {
  done: { glyph: '✓', bar: 'success', ink: 'success', word: '' },
  now: { glyph: '▶', bar: 'suggestion', ink: 'suggestion', word: '' },
  planned: { glyph: '○', bar: 'promptBorder', ink: 'inactive', word: '' },
  waiting: { glyph: '◔', bar: 'warning', ink: 'warning', word: 'waiting' },
  needs: { glyph: '?', bar: 'warning', ink: 'warning', word: 'needs you' },
  failed: { glyph: '✕', bar: 'error', ink: 'error', word: 'failed' },
  stopped: { glyph: '■', bar: 'inactive', ink: 'inactive', word: 'stopped' },
}

const worded = (name: string, mark: Mark): string => [name, MARKS[mark].word].filter(Boolean).join(' · ')
const inWords = (action: Action): string => [glyphOf(action), action.label, action.outcome === 'failed' ? FAILED.past : ''].filter(Boolean).join(' ')
const stateOf = (mark: Mark): string => (mark === 'failed' ? '' : [MARKS[mark].glyph, MARKS[mark].word].filter(Boolean).join(' '))

const chip = ({ Text }: Table, mark: Mark, name: string, isBold: boolean): RenderElement[] => [
  <Text color={MARKS[mark].ink}>{MARKS[mark].glyph}</Text>,
  <Text weight={isBold ? 'bold' : 'regular'}>{` ${name}`}</Text>,
]

export function closeButton({ Button, Text }: Table, scene: Scene): RenderElement | null {
  if (isClosed(scene.drill)) return null
  return (
    <Button key="all-steps" plain dimColor label="Close" onPress={scene.press(pressClose)}>
      <Text dimColor>✕</Text>
    </Button>
  )
}

function moveBox(table: Table, scene: Scene, move: MoveView, width: number): RenderElement {
  const { Box, Button, Svg, Text } = table
  const { glyph, ink } = MARKS[move.mark]
  const press = scene.press(pressMove(move.id))
  const isOpen = scene.drill.moveId === move.id
  const name = worded(move.label, move.mark)
  if (!Svg)
    return (
      <Button key={`move:${move.id}`} plain label={`${glyph} ${name}`} dimColor={move.mark === 'planned'} onPress={press}>
        {chip(table, move.mark, name, false)}
      </Button>
    )
  return (
    <Button key={`move:${move.id}`} plain label={`${glyph} ${name}`} onPress={press}>
      <Box flexDirection="column" width={width} overflow="hidden" {...(isOpen ? { backgroundColor: CARD_FILL } : {})}>
        <Box width={width} gap={move.segments.length > MOST_GAPPED_SEGMENTS ? 0 : SEGMENT_GAP}>
          {move.segments.map(mark => (
            <Box flexGrow={1} flexShrink={1} minWidth={0} height={BAR_ROWS} backgroundColor={MARKS[mark].bar} />
          ))}
        </Box>
        <Box gap={GAP_CELLS / 2} paddingX={GAP_CELLS / 2}>
          <Text color={ink}>{glyph}</Text>
          <Text weight={move.mark === 'now' || isOpen ? 'bold' : 'regular'} dimColor={move.mark === 'planned' && !isOpen} wrap="truncate-end">
            {name}
          </Text>
        </Box>
      </Box>
    </Button>
  )
}

function goalEnd({ Box, Svg, Text }: Table, words: string, isReached: boolean, width: number): RenderElement {
  const color = isReached ? 'success' : 'inactive'
  if (!Svg) return <Text dimColor>{`${GOAL_GLYPH} ${words}`}</Text>
  return (
    <Box flexDirection="column" width={width} flexShrink={0} overflow="hidden">
      <Box width={width} height={BAR_ROWS} backgroundColor={isReached ? MARKS.done.bar : MARKS.planned.bar} />
      <Box gap={GAP_CELLS / 2} paddingX={GAP_CELLS / 2}>
        <Text color={color}>{GOAL_GLYPH}</Text>
        <Text wrap="truncate-end">{words}</Text>
      </Box>
    </Box>
  )
}

function route(table: Table, scene: Scene): RenderElement {
  const { Box } = table
  const moves = movesOf(scene.journal, scene)
  const gain = gainOf(scene.journal)
  const isSaid = gain === ''
  const isReached = moves.every(move => move.mark === 'done')
  const isWide = scene.columns >= FEWEST_CELLS_FOR_GOAL
  const roomFor = (words: string): number => Math.max(FEWEST_LABEL_CELLS, words.length) + LABEL_ROOM
  const inRow = [...moves.map(move => worded(move.label, move.mark)), ...(isSaid || !isWide ? [] : [gain])]
  const needed = inRow.reduce((sum, words) => sum + roomFor(words), 0)
  const cellsFor = (words: string): number => Math.max(0, Math.floor(((scene.columns - GAP_CELLS * inRow.length) * roomFor(words)) / needed))
  return (
    <Box gap={GAP_CELLS} alignItems="flex-start" flexWrap={isWide && table.Svg ? 'nowrap' : 'wrap'}>
      {moves.map(move => moveBox(table, scene, move, cellsFor(worded(move.label, move.mark))))}
      {!isSaid && goalEnd(table, gain, isReached, isWide ? cellsFor(gain) : scene.columns)}
    </Box>
  )
}

const litActions = (scene: Scene): readonly Action[] | null => {
  const { journal, drill } = scene
  const opened = journal.actions.filter(action => action.id === drill.actionId)
  if (opened.length > 0) return opened
  return drill.group ? (groupOf(journal, drill.group)?.actions ?? null) : null
}

function bead({ Button, Svg, Text }: Table, scene: Scene, action: Action, isLead: boolean, focus: Focus): RenderElement {
  const label = inWords(action)
  return (
    <Button key={`bead:${action.id}`} plain label={label} onPress={scene.press(pressMark(action))}>
      {Svg ? (
        <Svg source={tile(action, isLead, focus)} alt={label} width={tileWidth(isLead)} height={TILE_HEIGHT} />
      ) : (
        <Text color={colorOf(action)} inverse={focus === 'lit'}>{glyphOf(action)}</Text>
      )}
    </Button>
  )
}

function countBead({ Button, Svg, Text }: Table, scene: Scene, actions: readonly Action[], focus: Focus): RenderElement | null {
  const [first] = actions
  if (!first) return null
  const label = `${glyphOf(first)} ${first.outcome === 'failed' ? FAILED.past : KINDS[first.kind].lane.toLowerCase()}`
  return (
    <Button key={`run:${first.id}`} plain label={label} onPress={scene.press(pressRun(first.id))}>
      {Svg ? (
        <Svg source={stackTile(actions, focus)} alt={label} width={STACK_WIDTH} height={TILE_HEIGHT} />
      ) : (
        <Text color={colorOf(first)} inverse={focus === 'lit'}>{`${glyphOf(first)}…`}</Text>
      )}
    </Button>
  )
}

function ribbon(table: Table, scene: Scene, actions: readonly Action[]): RenderElement {
  const { Box, Button } = table
  const { drill } = scene
  const lit = litActions(scene)
  const focusOf = (action: Action): Focus => (!lit ? 'none' : lit.some(each => each.id === action.id) ? 'lit' : 'faded')
  const room = BEADS_PER_PAGE * drill.pages
  const isOpened = (action: Action): boolean => action.id === drill.actionId
  const { shown } = newest(runsOf(actions), room, run => run.actions.some(isOpened))
  const isCutShort = shown.reduce((sum, run) => sum + run.actions.length, 0) < actions.length
  const beads = (held: readonly Action[], lead: Action): RenderElement[] =>
    held.map(action => bead(table, scene, action, action === lead, focusOf(action)))
  const run = ({ actions: held }: Run): RenderElement | null => {
    const [first] = held
    if (!first) return null
    const isLong = held.length >= LONG_RUN
    if (isLong && drill.runId !== first.id && !held.some(isOpened)) {
      return <Box flexShrink={0}>{countBead(table, scene, held, held.some(each => focusOf(each) === 'lit') ? 'lit' : focusOf(first))}</Box>
    }
    if (!isLong) return <Box flexShrink={0}>{beads(held, first)}</Box>
    const open = newest(held, room, isOpened)
    return (
      <Box flexShrink={1} minWidth={0} flexWrap="wrap" alignItems="center">
        {open.earlier > 0 && <Button key={`earlier:run:${first.id}`} plain dimColor label="Earlier" onPress={scene.press(showEarlier)} />}
        {beads(open.shown, open.shown[0] ?? first)}
        <Button key={`run:${first.id}`} plain dimColor label="−" onPress={scene.press(pressFold)} />
      </Box>
    )
  }
  return (
    <Box flexGrow={1} flexShrink={1} minWidth={0} flexWrap="wrap" alignItems="center" columnGap={GAP_CELLS / 2}>
      {isCutShort && <Button key={`earlier:${actions[0]?.stepId}`} plain dimColor label="Earlier" onPress={scene.press(showEarlier)} />}
      {shown.map(run)}
    </Box>
  )
}

function stepName(table: Table, scene: Scene, { step, mark }: StepRow): RenderElement {
  const { Box, Button, Text } = table
  const press = scene.press(pressGroup({ kind: 'step', id: step.id }))
  const isOpen = isOpened(scene.drill, { kind: 'step', id: step.id }) && scene.drill.actionId === ''
  const name = worded(step.short, mark)
  const { glyph, ink } = MARKS[mark]
  return (
    <Box gap={GAP_CELLS / 2} alignItems="center">
      <Button key={`mark:${step.id}`} plain label={glyph} onPress={press}>
        <Text color={ink}>{glyph}</Text>
      </Button>
      <Button key={`step:${step.id}`} plain label={name} dimColor={mark === 'planned'} onPress={press}>
        <Text weight={isOpen ? 'bold' : 'regular'}>{name}</Text>
      </Button>
    </Box>
  )
}

function wordTile({ Box, Svg, Text }: Table, scene: Scene, label: string, actions: readonly Action[]): { said: string; face: RenderElement } | null {
  const [first] = actions
  if (!first) return null
  const mark = groupMark(scene.journal, scene, actions)
  const state = stateOf(mark)
  const isOpen = scene.drill.actionId === first.id && actions.length === 1
  const base = actions.length === 1 ? inWords(first) : `${glyphOf(first)} ${label}`
  const said = [base, state].filter(Boolean).join(' ')
  const width = Math.max(NARROWEST_TILE, Math.floor((scene.columns - STEP_CELLS - CARD_PADDING * 2) / TILES_ACROSS) - GAP_CELLS * 2)
  const { glyph, ink, word } = MARKS[mark]
  const tail = (
    <Text color={ink}>{state === '' ? '' : ` ${state}`}</Text>
  )
  const face = Svg ? (
    <Box width={width} gap={GAP_CELLS / 2} alignItems="center" overflow="hidden">
      <Text color={ink}>{glyph}</Text>
      <Svg source={icon(first)} alt={KINDS[first.kind].lane} width={ICON_SIZE} height={ICON_SIZE} />
      <Text weight={isOpen ? 'bold' : 'regular'} wrap="truncate-end">
        {label}
      </Text>
      {word !== '' && <Text color={ink}>{word}</Text>}
    </Box>
  ) : (
    <Text>
      <Text color={colorOf(first)}>{glyphOf(first)}</Text>
      {` ${label}`}
      {mark === 'failed' && <Text color={MARKS.failed.ink}>{` ${FAILED.past}`}</Text>}
      {tail}
    </Text>
  )
  return { said, face }
}

function wordTiles<Item>(table: Table, scene: Scene, items: readonly Item[], isKept: (item: Item) => boolean, draw: (item: Item) => RenderElement | null): RenderElement {
  const { Box, Button, Text } = table
  const { shown, earlier } = newest(items, TILES_PER_PAGE * scene.drill.pages, isKept)
  return (
    <Box columnGap={GAP_CELLS} flexWrap="wrap">
      {shown.map(draw)}
      {items.length === 0 && <Text dimColor>Nothing yet</Text>}
      {earlier > 0 && <Button key="earlier" plain dimColor label="Earlier" onPress={scene.press(showEarlier)} />}
    </Box>
  )
}

function partTiles(table: Table, scene: Scene, actions: readonly Action[]): RenderElement {
  const { Button } = table
  return wordTiles<Part>(table, scene, partsOf(actions), () => false, part => {
    const drawn = wordTile(table, scene, part.label, part.actions)
    if (!drawn) return null
    return (
      <Button key={`part:${part.id}`} plain label={drawn.said} onPress={scene.press(pressPart(part))}>
        {drawn.face}
      </Button>
    )
  })
}

function actionTiles(table: Table, scene: Scene, actions: readonly Action[]): RenderElement {
  const { Button } = table
  return wordTiles<Action>(table, scene, actions, action => action.id === scene.drill.actionId, action => {
    const drawn = wordTile(table, scene, shortLabel(action), [action])
    if (!drawn) return null
    return (
      <Button key={`action:${action.id}`} plain label={drawn.said} onPress={scene.press(pressAction(action.id))}>
        {drawn.face}
      </Button>
    )
  })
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

function actionDetail(table: Table, action: Action): RenderElement {
  const { Box, Svg, Text } = table
  return edged(
    table,
    colorOf(action),
    <Box key={`detail:${action.id}`} gap={GAP_CELLS / 2} alignItems="center">
      {Svg && <Svg source={icon(action)} alt={KINDS[action.kind].lane} width={ICON_SIZE} height={ICON_SIZE} />}
      <Text weight="bold">{action.label}</Text>
      {action.outcome === 'failed' && <Text color={MARKS.failed.ink}>{FAILED.past}</Text>}
    </Box>,
  )
}

function groupDetail(table: Table, scene: Scene, group: GroupView): RenderElement {
  const { Box, Text } = table
  const { journal, drill } = scene
  const kind = drill.group?.kind
  const opened = journal.actions.find(action => action.id === drill.actionId)
  if (kind === 'step' && opened) return actionDetail(table, opened)
  const step = kind === 'step' ? stepsOf(journal).find(each => each.id === drill.group?.id) : undefined
  return (
    <Box flexDirection="column" gap={GAP_CELLS / 2}>
      {step && step.title !== step.short && <Text weight="bold" wrap="truncate-end">{step.title}</Text>}
      {group.learned !== '' && edged(table, 'text', <Text wrap="wrap">{`Learned: ${group.learned}`}</Text>)}
      {step ? partTiles(table, scene, group.actions) : actionTiles(table, scene, group.actions)}
      {opened && actionDetail(table, opened)}
    </Box>
  )
}

function openedStepId({ journal, drill }: Scene): string {
  if (drill.group?.kind === 'step') return drill.group.id
  return drill.group?.kind === 'part' ? (groupOf(journal, drill.group)?.actions[0]?.stepId ?? '') : ''
}

function foldedMark({ Button, Text }: Table, scene: Scene, { step, mark }: StepRow): RenderElement {
  const shown = step.failures > 0 && mark === 'done' ? 'failed' : mark
  const { glyph, ink } = MARKS[shown]
  return (
    <Button key={`fold:${step.id}`} plain label={step.title} onPress={scene.press(pressGroup({ kind: 'step', id: step.id }))}>
      <Text color={ink} weight={isOpened(scene.drill, { kind: 'step', id: step.id }) ? 'bold' : 'regular'}>
        {glyph}
      </Text>
    </Button>
  )
}

function moveSteps(table: Table, scene: Scene): RenderElement | null {
  const { Box, Button, Text } = table
  const move = movesOf(scene.journal, scene).find(each => each.id === scene.drill.moveId)
  if (!move) return null
  const { begun, ahead } = rowsOf(move.steps, step => stepMark(scene.journal, scene, step))
  const openedId = openedStepId(scene)
  const older = begun.length > ROWS_PER_PAGE ? begun.slice(0, 1 - ROWS_PER_PAGE) : []
  const shown = begun.slice(older.length)
  const next = ahead.slice(0, ROWS_PER_PAGE * scene.drill.pages)
  const isIn = (rows: readonly StepRow[]): boolean => rows.some(row => row.step.id === openedId)
  const group = scene.drill.group && groupOf(scene.journal, scene.drill.group)
  const panel = <Box paddingLeft={table.Svg ? STEP_CELLS + GAP_CELLS : PANEL_INDENT}>{group ? groupDetail(table, scene, group) : null}</Box>
  const stepRow = (row: StepRow): RenderElement => (
    <Box flexDirection="column" gap={GAP_CELLS / 2}>
      <Box gap={GAP_CELLS} alignItems="center">
        <Box width={table.Svg ? STEP_CELLS : undefined} flexShrink={0}>
          {stepName(table, scene, row)}
        </Box>
        {ribbon(table, scene, row.step.actions)}
      </Box>
      {row.step.id === openedId && panel}
    </Box>
  )
  return (
    <Box flexDirection="column" gap={GAP_CELLS / 2} {...(table.Svg ? { backgroundColor: CARD_FILL, padding: CARD_PADDING } : {})}>
      {older.length > 0 && (
        <Box gap={GAP_CELLS} alignItems="flex-start">
          <Box width={table.Svg ? STEP_CELLS : undefined} flexShrink={0}>
            <Text dimColor>{`${older.length} earlier`}</Text>
          </Box>
          <Box flexGrow={1} flexShrink={1} minWidth={0} flexWrap="wrap" columnGap={GAP_CELLS / 2}>
            {older.map(row => foldedMark(table, scene, row))}
          </Box>
        </Box>
      )}
      {older.filter(row => row.step.id === openedId).map(stepRow)}
      {shown.map(stepRow)}
      {ahead.length > 0 && (
        <Box gap={GAP_CELLS} flexWrap="wrap">
          {next.map(row => stepName(table, scene, row))}
          {ahead.length > next.length && <Button key="more:steps" plain dimColor label={`+${ahead.length - next.length}`} onPress={scene.press(showEarlier)} />}
        </Box>
      )}
      {isIn(ahead) && panel}
      {move.steps.length === 0 && <Text dimColor>Nothing yet</Text>}
    </Box>
  )
}

export function drawRoute(table: Table, scene: Scene): RenderElement {
  const { Box } = table
  return (
    <Box flexDirection="column" gap={GAP_CELLS / 2}>
      {route(table, scene)}
      {scene.drill.moveId !== '' && moveSteps(table, scene)}
    </Box>
  )
}
