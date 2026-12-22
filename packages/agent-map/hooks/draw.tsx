import type { RenderElement } from 'claude-code'

import type { AgentMapAction } from '../types'
import { BEADS_PER_PAGE, LONG_RUN, ROWS_PER_PAGE, TILES_PER_PAGE, VIEWS, VIEW_ORDER, groupOf, isClosed, isOpened, newest, pressAction, pressAllSteps, pressFold, pressGroup, pressMark, pressMove, pressPart, pressRun, pressStuck, pressView, pressWhole, showEarlier } from './drill'
import type { GroupView } from './drill'
import { moveHolding, movesOf, stepMarksOf } from './moves'
import type { MoveView } from './moves'
import { ICON_SIZE, TILE_HEIGHT, colorOf, countTile, countWidth, icon, ticksInWords, tile, tileWidth } from './pictures'
import type { Focus } from './pictures'
import { partsOf, rowsOf, runsOf, shortLabel } from './ribbon'
import type { Part, Run, StepRow } from './ribbon'
import { failureReason } from './text'
import { CARD_FILL, GAP_CELLS } from './scene'
import type { Scene, Table } from './scene'
import { DONE_COLOR, FAILED, KINDS, NEEDS_PERSON, gainOf, hasContent, standingOf, stepsOf } from './view'
import type { Mark, Standing } from './view'
import { DRAWINGS, learnedList } from './views'

type Look = { glyph: string; words: string; bar: string; ink: string }

const BAR_ROWS = 0.3
const GOAL_GLYPH = '⚑'
const LABEL_ROOM = 4
const FEWEST_LABEL_CELLS = 14
const FEWEST_CELLS_FOR_GOAL = 72
const STEP_CELLS = 19
const TILES_ACROSS = 3
const NARROWEST_TILE = 20
const EDGE_CELLS = 0.4
const PANEL_INDENT = 2
const CARD_PADDING = 1
const SEGMENT_GAP = 0.25
const MOST_GAPPED_SEGMENTS = 12
const RESULT_LINES = 2
const REASON_LIMIT = 200
const FEWEST_TEXT_CELLS = 20
const MARKS: Record<Mark, Look> = {
  done: { glyph: '✓', words: 'done', bar: DONE_COLOR, ink: DONE_COLOR },
  now: { glyph: '▶', words: 'under way', bar: 'text', ink: 'text' },
  planned: { glyph: '○', words: 'planned', bar: '#80808055', ink: 'inactive' },
}
const OUTCOME_WORDS = { running: 'running', passed: '', failed: 'failed', stopped: 'stopped' } as const

const glyphOf = (action: AgentMapAction): string => (action.outcome === 'failed' ? FAILED.glyph : KINDS[action.kind].glyph)
const callCount = (action: AgentMapAction): string => (action.helperCalls ? `${action.helperCalls} ${action.helperCalls === 1 ? 'call' : 'calls'}` : '')
const notesOf = (action: AgentMapAction): string => [callCount(action), OUTCOME_WORDS[action.outcome]].filter(Boolean).join(' ')
const inWords = (action: AgentMapAction): string => [glyphOf(action), action.label, notesOf(action)].filter(Boolean).join(' ')

function standingWord({ Button, Text }: Table, scene: Scene, standing: Standing): RenderElement {
  const words = (
    <Text color={standing.tone} weight="bold">
      {standing.word}
    </Text>
  )
  const failure = scene.journal.actions.find(action => action.id === standing.stuckActionId)
  if (failure) {
    return (
      <Button key="stuck" plain label={`${standing.word}. Show the failing action`} onPress={scene.press(pressStuck(failure, moveHolding(scene.journal, failure.id)))}>
        {words}
      </Button>
    )
  }
  if (standing.word !== NEEDS_PERSON) return words
  return (
    <Button key="needs" plain label={`${standing.word}: ${standing.sentence}`} onPress={scene.press(pressGroup({ kind: 'score', id: 'asked' }))}>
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
          {scene.drill.view === 'map' && (
            <Button key="views" plain dimColor label="Other views" onPress={scene.press(pressView('plan'))}>
              <Text dimColor>⋯</Text>
            </Button>
          )}
          <Button key="all-steps" plain dimColor label="Close" onPress={scene.press(pressAllSteps)}>
            <Text dimColor>✕</Text>
          </Button>
        </Box>
      )}
    </Box>
  )
}

function moveBox({ Box, Button, Svg, Text }: Table, scene: Scene, move: MoveView, width: number): RenderElement {
  const { glyph, words, ink } = MARKS[move.mark]
  const segments = stepMarksOf(move)
  const press = scene.press(pressMove(move.id))
  const isOpen = scene.drill.moveId === move.id
  if (!Svg) return <Button key={`move:${move.id}`} plain label={`${glyph} ${move.label}`} dimColor={move.mark === 'planned'} onPress={press} />
  return (
    <Button key={`move:${move.id}`} plain label={`${move.label}, ${words}`} onPress={press}>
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

function goalEnd({ Box, Svg, Text }: Table, words: string, isReached: boolean, width: number): RenderElement {
  const color = isReached ? DONE_COLOR : 'inactive'
  if (!Svg) return <Text dimColor>{`${GOAL_GLYPH} ${words}`}</Text>
  return (
    <Box flexDirection="column" width={width} flexShrink={0} overflow="hidden">
      <Box width={width} height={BAR_ROWS} backgroundColor={isReached ? DONE_COLOR : MARKS.planned.bar} />
      <Box gap={GAP_CELLS / 2} paddingX={GAP_CELLS / 2}>
        <Text color={color}>{GOAL_GLYPH}</Text>
        <Text wrap="truncate-end">{words}</Text>
      </Box>
    </Box>
  )
}

function route(table: Table, scene: Scene): RenderElement {
  const { Box } = table
  const moves = movesOf(scene.journal, scene.isWorking)
  const gain = gainOf(scene.journal)
  const isSaid = gain.words === '' || gain.words === standingOf(scene.journal, scene.isWorking).now
  const isReached = moves.every(move => move.mark === 'done')
  const isWide = scene.columns >= FEWEST_CELLS_FOR_GOAL
  const roomFor = (words: string): number => Math.max(FEWEST_LABEL_CELLS, words.length) + LABEL_ROOM
  const inRow = [...moves.map(move => move.label), ...(isSaid || !isWide ? [] : [gain.words])]
  const needed = inRow.reduce((sum, words) => sum + roomFor(words), 0)
  const cellsFor = (words: string): number => Math.floor(((scene.columns - GAP_CELLS * inRow.length) * roomFor(words)) / needed)
  return (
    <Box gap={GAP_CELLS} alignItems="flex-start" flexWrap={isWide && table.Svg ? 'nowrap' : 'wrap'}>
      {moves.map(move => moveBox(table, scene, move, cellsFor(move.label)))}
      {!isSaid && goalEnd(table, gain.words, isReached, isWide ? cellsFor(gain.words) : scene.columns)}
    </Box>
  )
}

const litActions = (scene: Scene): readonly AgentMapAction[] | null => {
  const { journal, drill } = scene
  const opened = journal.actions.filter(action => action.id === drill.actionId)
  if (opened.length > 0) return opened
  return drill.group && drill.group.kind !== 'score' ? (groupOf(journal, drill.group)?.actions ?? null) : null
}

function bead({ Box, Button, Svg, Text }: Table, scene: Scene, action: AgentMapAction, isLead: boolean, focus: Focus): RenderElement {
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

function countBead({ Button, Svg, Text }: Table, scene: Scene, key: string, actions: readonly AgentMapAction[], focus: Focus): RenderElement | null {
  const [first] = actions
  if (!first) return null
  const label = `${glyphOf(first)} ${actions.length} ${first.outcome === 'failed' ? FAILED.past : KINDS[first.kind].lane.toLowerCase()}`
  return (
    <Button key={key} plain label={label} onPress={scene.press(pressRun(first.id))}>
      {Svg ? (
        <Svg source={countTile(actions, focus)} alt={label} width={countWidth(actions.length)} height={TILE_HEIGHT} />
      ) : (
        <Text color={colorOf(first)} inverse={focus === 'lit'}>{`${glyphOf(first)}${actions.length}`}</Text>
      )}
    </Button>
  )
}

function ribbon(table: Table, scene: Scene, actions: readonly AgentMapAction[]): RenderElement {
  const { Box, Button } = table
  const { drill } = scene
  const lit = litActions(scene)
  const focusOf = (action: AgentMapAction): Focus => (!lit ? 'none' : lit.some(each => each.id === action.id) ? 'lit' : 'faded')
  const room = BEADS_PER_PAGE * drill.pages
  const isOpened = (action: AgentMapAction): boolean => action.id === drill.actionId
  const { shown } = newest(runsOf(actions), room, run => run.actions.some(isOpened))
  const hidden = actions.length - shown.reduce((sum, run) => sum + run.actions.length, 0)
  const beads = (held: readonly AgentMapAction[], lead: AgentMapAction): RenderElement[] =>
    held.map(action => bead(table, scene, action, action === lead, focusOf(action)))
  const run = ({ actions: held }: Run): RenderElement | null => {
    const [first] = held
    if (!first) return null
    const isLong = held.length >= LONG_RUN
    if (isLong && drill.runId !== first.id && !held.some(isOpened)) {
      return <Box flexShrink={0}>{countBead(table, scene, `run:${first.id}`, held, held.some(each => focusOf(each) === 'lit') ? 'lit' : focusOf(first))}</Box>
    }
    if (!isLong) return <Box flexShrink={0}>{beads(held, first)}</Box>
    const open = newest(held, room, isOpened)
    return (
      <Box flexShrink={1} minWidth={0} flexWrap="wrap" alignItems="center">
        {open.earlier > 0 && <Button key={`earlier:run:${first.id}`} plain dimColor label={`+${open.earlier}`} onPress={scene.press(showEarlier)} />}
        {beads(open.shown, open.shown[0] ?? first)}
        <Button key={`run:${first.id}`} plain dimColor label="−" onPress={scene.press(pressFold)} />
      </Box>
    )
  }
  return (
    <Box flexGrow={1} flexShrink={1} minWidth={0} flexWrap="wrap" alignItems="center" columnGap={GAP_CELLS / 2}>
      {hidden > 0 && <Button key={`earlier:${actions[0]?.stepId}`} plain dimColor label={`+${hidden}`} onPress={scene.press(showEarlier)} />}
      {shown.map(run)}
    </Box>
  )
}

function stepName({ Box, Button, Svg, Text }: Table, scene: Scene, { step, mark }: StepRow): RenderElement {
  const { glyph, words, ink } = MARKS[mark]
  const press = scene.press(pressGroup({ kind: 'step', id: step.id }))
  const isOpen = isOpened(scene.drill, { kind: 'step', id: step.id }) && scene.drill.actionId === ''
  if (!Svg) return <Button key={`step:${step.id}`} plain label={`${glyph} ${step.short}`} dimColor={mark === 'planned'} onPress={press} />
  return (
    <Button key={`step:${step.id}`} plain label={`Step ${step.number}: ${step.title}, ${words}, ${ticksInWords(step.actions)}`} onPress={press}>
      <Box width={STEP_CELLS} gap={GAP_CELLS / 2} flexShrink={0} overflow="hidden">
        <Text color={ink}>{glyph}</Text>
        <Text weight={mark === 'now' || isOpen ? 'bold' : 'regular'} dimColor={mark === 'planned'} wrap="truncate-end">
          {step.short}
        </Text>
      </Box>
    </Button>
  )
}

function wordTile({ Box, Button, Svg, Text }: Table, scene: Scene, key: string, label: string, actions: readonly AgentMapAction[], press: () => Promise<unknown>): RenderElement | null {
  const [first] = actions
  if (!first) return null
  const count = actions.length > 1 ? `${actions.length}` : ''
  const notes = actions.length === 1 ? notesOf(first) : count
  const isOpen = scene.drill.actionId === first.id && actions.length === 1
  const said = actions.length === 1 ? inWords(first) : `${glyphOf(first)} ${label} ${count}`
  const width = Math.max(NARROWEST_TILE, Math.floor((scene.columns - STEP_CELLS - CARD_PADDING * 2) / TILES_ACROSS) - GAP_CELLS * 2)
  return (
    <Button key={key} plain label={said} onPress={press}>
      {Svg ? (
        <Box width={width} gap={GAP_CELLS / 2} alignItems="center" overflow="hidden">
          <Svg source={icon(first)} alt={KINDS[first.kind].lane} width={ICON_SIZE} height={ICON_SIZE} />
          <Text weight={isOpen ? 'bold' : 'regular'} wrap="truncate-end">{label}</Text>
          {count !== '' && <Text dimColor tabular>{count}</Text>}
        </Box>
      ) : (
        <Text>
          <Text color={colorOf(first)}>{glyphOf(first)}</Text>
          {` ${label}`}
          {notes !== '' && <Text dimColor>{` ${notes}`}</Text>}
        </Text>
      )}
    </Button>
  )
}

function wordTiles<Item>(table: Table, scene: Scene, items: readonly Item[], isKept: (item: Item) => boolean, draw: (item: Item) => RenderElement | null): RenderElement {
  const { Box, Button, Text } = table
  const { shown, earlier } = newest(items, TILES_PER_PAGE * scene.drill.pages, isKept)
  return (
    <Box columnGap={GAP_CELLS} flexWrap="wrap">
      {shown.map(draw)}
      {items.length === 0 && <Text dimColor>Nothing yet</Text>}
      {earlier > 0 && <Button key="earlier" plain dimColor label={`+${earlier}`} onPress={scene.press(showEarlier)} />}
    </Box>
  )
}

const partTiles = (table: Table, scene: Scene, actions: readonly AgentMapAction[]): RenderElement =>
  wordTiles<Part>(table, scene, partsOf(actions), () => false, part => wordTile(table, scene, `part:${part.id}`, part.label, part.actions, scene.press(pressPart(part))))

const actionTiles = (table: Table, scene: Scene, actions: readonly AgentMapAction[]): RenderElement =>
  wordTiles<AgentMapAction>(table, scene, actions, action => action.id === scene.drill.actionId, action =>
    wordTile(table, scene, `action:${action.id}`, shortLabel(action), [action], scene.press(pressAction(action.id))),
  )

function edged({ Box, Svg }: Table, color: string, content: RenderElement): RenderElement {
  if (!Svg) return <Box paddingLeft={PANEL_INDENT}>{content}</Box>
  return (
    <Box gap={GAP_CELLS}>
      <Box width={EDGE_CELLS} flexShrink={0} backgroundColor={color} />
      <Box flexGrow={1} flexShrink={1} minWidth={0}>{content}</Box>
    </Box>
  )
}

const rowsIn = (lines: readonly string[], cells: number): number => lines.reduce((sum, line) => sum + Math.max(1, Math.ceil(line.length / cells)), 0)
const linesOf = (text: string): string[] => text.split('\n').filter(line => line.trim())

function actionDetail(table: Table, scene: Scene, action: AgentMapAction): RenderElement {
  const { Box, Button, Svg, Text } = table
  const { isWhole } = scene.drill
  const isFailed = action.outcome === 'failed'
  const notes = Svg && isFailed ? callCount(action) : notesOf(action)
  const report = action.report || (action.outcome === 'running' ? 'Still running' : 'No text came back')
  const lines = linesOf(report)
  const reason = isFailed ? failureReason(report, REASON_LIMIT) : ''
  const gist = reason ? [reason] : lines.slice(0, RESULT_LINES)
  const command = linesOf(action.detail)
  const cells = Math.max(FEWEST_TEXT_CELLS, scene.columns - (Svg ? STEP_CELLS + GAP_CELLS * 2 + CARD_PADDING * 2 : PANEL_INDENT * 2))
  const hidden = rowsIn(command, cells) - Math.min(1, command.length) + rowsIn(lines, cells) - gist.length
  const oneLine = { wrap: 'truncate-end', maxLines: 1 } as const
  return edged(
    table,
    colorOf(action),
    <Box key={`detail:${action.id}`} flexDirection="column">
      <Box gap={GAP_CELLS / 2} alignItems="center">
        {Svg && <Svg source={icon(action)} alt={KINDS[action.kind].lane} width={ICON_SIZE} height={ICON_SIZE} />}
        <Text weight="bold">{action.label}</Text>
        {notes !== '' && <Text color={isFailed ? FAILED.color : 'inactive'}>{notes}</Text>}
      </Box>
      {action.detail !== '' && <Text mono dimColor {...(isWhole ? { wrap: 'wrap' } : oneLine)}>{isWhole ? action.detail : command[0]}</Text>}
      {isWhole ? <Text mono wrap="wrap">{report}</Text> : gist.map(line => <Text mono {...oneLine}>{line}</Text>)}
      {hidden > 0 && <Button key="whole" plain dimColor label={isWhole ? '−' : `+${hidden}`} onPress={scene.press(pressWhole)} />}
    </Box>,
  )
}

function groupDetail(table: Table, scene: Scene, group: GroupView): RenderElement {
  const { Box, Text } = table
  const { journal, drill } = scene
  const kind = drill.group?.kind
  const opened = journal.actions.find(action => action.id === drill.actionId)
  if (kind === 'step' && opened) return actionDetail(table, scene, opened)
  if (kind === 'score' && drill.group?.id === 'asked') return edged(table, 'warning', <Text wrap="wrap">{journal.question || journal.waitingFor || 'Nothing'}</Text>)
  if (kind === 'score' && drill.group?.id === 'learned') return learnedList(table, scene)
  const step = kind === 'step' ? stepsOf(journal).find(each => each.id === drill.group?.id) : undefined
  return (
    <Box flexDirection="column" gap={GAP_CELLS / 2}>
      {step && step.title !== step.short && <Text weight="bold" wrap="truncate-end">{step.title}</Text>}
      {group.learned !== '' && edged(table, 'text', <Text wrap="wrap">{`Learned: ${group.learned}`}</Text>)}
      {step ? partTiles(table, scene, group.actions) : actionTiles(table, scene, group.actions)}
      {opened && actionDetail(table, scene, opened)}
    </Box>
  )
}

function detail(table: Table, scene: Scene): RenderElement | null {
  const group = scene.drill.group && groupOf(scene.journal, scene.drill.group)
  return group ? groupDetail(table, scene, group) : null
}

function openedStepId({ journal, drill }: Scene): string {
  if (drill.group?.kind === 'step') return drill.group.id
  return drill.group?.kind === 'part' ? (groupOf(journal, drill.group)?.actions[0]?.stepId ?? '') : ''
}

function foldedMark({ Button, Text }: Table, scene: Scene, { step, mark }: StepRow): RenderElement {
  const isFailed = step.failures > 0
  const { glyph, words, ink } = MARKS[mark]
  return (
    <Button key={`fold:${step.id}`} plain label={`Step ${step.number}: ${step.title}, ${isFailed ? FAILED.past : words}`} onPress={scene.press(pressGroup({ kind: 'step', id: step.id }))}>
      <Text color={isFailed ? FAILED.color : ink} weight={isOpened(scene.drill, { kind: 'step', id: step.id }) ? 'bold' : 'regular'}>
        {isFailed ? FAILED.glyph : glyph}
      </Text>
    </Button>
  )
}

function moveSteps(table: Table, scene: Scene): RenderElement | null {
  const { Box, Button, Text } = table
  const move = movesOf(scene.journal, scene.isWorking).find(each => each.id === scene.drill.moveId)
  if (!move) return null
  const { begun, ahead } = rowsOf(move.steps, scene.isWorking)
  const openedId = openedStepId(scene)
  const older = begun.length > ROWS_PER_PAGE ? begun.slice(0, 1 - ROWS_PER_PAGE) : []
  const shown = begun.slice(older.length)
  const next = ahead.slice(0, ROWS_PER_PAGE * scene.drill.pages)
  const isIn = (rows: readonly StepRow[]): boolean => rows.some(row => row.step.id === openedId)
  const panel = <Box paddingLeft={table.Svg ? STEP_CELLS + GAP_CELLS : PANEL_INDENT}>{detail(table, scene)}</Box>
  const stepRow = (row: StepRow): RenderElement => (
    <Box flexDirection="column" gap={GAP_CELLS / 2}>
      <Box gap={GAP_CELLS} alignItems="center">
        {stepName(table, scene, row)}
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

function overview(table: Table, scene: Scene, view: keyof typeof VIEWS): RenderElement {
  const { Box, Button } = table
  return (
    <Box flexDirection="column" gap="xs">
      <Box gap={GAP_CELLS} flexWrap="wrap">
        {VIEW_ORDER.map(each => (
          <Button key={`view:${each}`} label={VIEWS[each]} variant={each === view ? 'primary' : 'secondary'} onPress={scene.press(pressView(each))} />
        ))}
      </Box>
      {DRAWINGS[view](table, scene)}
    </Box>
  )
}

export function drawMap(table: Table, scene: Scene): RenderElement {
  const { Box } = table
  const { journal, drill, isWorking } = scene
  const { view } = drill
  const isInMove = view === 'map' && drill.moveId !== '' && (drill.group?.kind === 'step' || drill.group?.kind === 'part')
  return (
    <Box flexDirection="column" gap={GAP_CELLS / 2}>
      {header(table, scene)}
      {view === 'map' && hasContent(journal, isWorking) && route(table, scene)}
      {view === 'map' && drill.moveId !== '' && moveSteps(table, scene)}
      {view !== 'map' && overview(table, scene, view)}
      {!isInMove && detail(table, scene)}
    </Box>
  )
}
