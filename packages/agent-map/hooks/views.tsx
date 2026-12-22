import type { RenderElement } from 'claude-code'

import type { AgentMapAction, AgentMapView } from '../types'
import { pressGroup, pressMark } from './drill'
import { BRANCH_HEIGHT, PIPS_HEIGHT, RING_SIZE, branch, colorOf, pips, ring, ticksInWords } from './pictures'
import { CARD_FILL, GAP_CELLS, OPENED_FILL, failureMark, stepLine } from './scene'
import type { Scene, Table } from './scene'
import { FAILED, KINDS, KIND_ORDER, STATUS_MARKS, actionsOf, percentDone, placesOf, scoresOf, standingOf, stepsOf } from './view'
import type { PlaceView, ScoreView, StepView } from './view'

type Lane = { name: string; holds: (action: AgentMapAction) => boolean }
type Drawing = (table: Table, scene: Scene) => RenderElement

const LANE_NAME_CELLS = 9
const MARK_CELLS = 2
const MARK_FILL_CELLS = 1.7
const MARK_FILL_ROWS = 0.8
const MARK_INK = '#111111'
const BRANCH_CELLS = 3
const PLACE_CELLS = 19
const RING_CELLS = 7
const NARROWEST_TILE = 12
const SEGMENT_FEWEST_CELLS = 4
const LEARNED_SHARE = 0.45

const TIMELINE_LANES: readonly Lane[] = KIND_ORDER.map(kind => ({ name: KINDS[kind].lane, holds: action => action.kind === kind }))
const BRANCH_LANES: readonly Lane[] = [
  { name: 'Agent', holds: action => action.kind !== 'helper' },
  { name: 'Helpers', holds: action => action.kind === 'helper' },
]

const glyphOf = (action: AgentMapAction): string => (action.outcome === 'failed' ? FAILED.glyph : KINDS[action.kind].glyph)
const markInWords = (action: AgentMapAction): string => `${KINDS[action.kind].lane}: ${action.label}, ${action.outcome}`

function recent(scene: Scene, room: number): { shown: readonly AgentMapAction[]; earlier: number } {
  const actions = actionsOf(scene.journal)
  const shown = actions.slice(-Math.max(1, room))
  return { shown, earlier: actions.length - shown.length }
}

function mark({ Box, Button, Svg, Text }: Table, scene: Scene, action: AgentMapAction): RenderElement {
  const isFailed = action.outcome === 'failed'
  return (
    <Box width={MARK_CELLS} flexShrink={0}>
      {Svg ? (
        <Button key={`mark:${action.id}`} plain label={markInWords(action)} onPress={scene.press(pressMark(action))}>
          <Box width={MARK_FILL_CELLS} height={MARK_FILL_ROWS} justifyContent="center" alignItems="center" backgroundColor={colorOf(action)}>
            <Text size="caption" color={MARK_INK}>{isFailed ? FAILED.glyph : action.outcome === 'running' ? '…' : ' '}</Text>
          </Box>
        </Button>
      ) : (
        <Button key={`mark:${action.id}`} plain label={glyphOf(action)} onPress={scene.press(pressMark(action))} />
      )}
    </Box>
  )
}

function lane(table: Table, scene: Scene, shown: readonly AgentMapAction[], { name, holds }: Lane): RenderElement {
  const { Box, Text } = table
  const places = shown.flatMap((action, index) => (holds(action) ? [{ action, index }] : []))
  return (
    <Box alignItems="center">
      <Box width={LANE_NAME_CELLS} flexShrink={0}>
        <Text dimColor size="caption" wrap="truncate-end">{name}</Text>
      </Box>
      {places.flatMap(({ action, index }, position) => {
        const skipped = index - ((places[position - 1]?.index ?? -1) + 1)
        return [skipped > 0 ? <Box width={skipped * MARK_CELLS} flexShrink={0} /> : null, mark(table, scene, action)]
      })}
    </Box>
  )
}

type Segment = { step: StepView; count: number }

function segmentsOf(shown: readonly AgentMapAction[], steps: readonly StepView[]): Segment[] {
  const segments: Segment[] = []
  for (const action of shown) {
    const step = steps.find(each => each.id === action.stepId)
    const last = segments.at(-1)
    if (last && last.step.id === step?.id) last.count += 1
    else if (step) segments.push({ step, count: 1 })
  }
  return segments
}

function stepNames({ Box, Button, Text }: Table, scene: Scene, shown: readonly AgentMapAction[], slot: number, indent: number): RenderElement {
  return (
    <Box paddingLeft={indent}>
      {segmentsOf(shown, stepsOf(scene.journal)).map(({ step, count }, index) => {
        const cells = count * slot
        return (
          <Box width={cells} flexShrink={0} overflow="hidden">
            {cells >= SEGMENT_FEWEST_CELLS && (
              <Button key={`segment:${index}:${step.id}`} plain label={`Step ${step.number}: ${step.title}`} onPress={scene.press(pressGroup({ kind: 'step', id: step.id }))}>
                <Box width={cells} overflow="hidden">
                  <Text size="caption" dimColor={step.status !== 'in_progress'} wrap="truncate-end">{step.short}</Text>
                </Box>
              </Button>
            )}
          </Box>
        )
      })}
    </Box>
  )
}

const earlierNote = ({ Text }: Table, earlier: number): RenderElement | null =>
  earlier > 0 ? <Text size="caption" dimColor>{`+${earlier} earlier`}</Text> : null

function lanes(table: Table, scene: Scene, rows: readonly Lane[]): RenderElement {
  const { Box } = table
  const { shown, earlier } = recent(scene, Math.floor((scene.columns - LANE_NAME_CELLS) / MARK_CELLS))
  return (
    <Box flexDirection="column">
      {rows.map(row => lane(table, scene, shown, row))}
      {table.Svg && stepNames(table, scene, shown, MARK_CELLS, LANE_NAME_CELLS)}
      {earlierNote(table, earlier)}
    </Box>
  )
}

function branches(table: Table, scene: Scene): RenderElement {
  const { Box, Button, Svg, Text } = table
  if (!Svg) return lanes(table, scene, BRANCH_LANES)
  const { shown, earlier } = recent(scene, Math.floor(scene.columns / BRANCH_CELLS) - 1)
  return (
    <Box flexDirection="column">
      <Box>
        {shown.map(action => (
          <Box width={BRANCH_CELLS} flexShrink={0}>
            <Button key={`mark:${action.id}`} plain label={markInWords(action)} onPress={scene.press(pressMark(action))}>
              <Box width={BRANCH_CELLS} overflow="hidden">
                <Svg source={branch(action)} alt={markInWords(action)} height={BRANCH_HEIGHT} />
              </Box>
            </Button>
          </Box>
        ))}
        <Text>⚑</Text>
      </Box>
      {stepNames(table, scene, shown, BRANCH_CELLS, 0)}
      {earlierNote(table, earlier)}
    </Box>
  )
}

function placeCard({ Box, Button, Svg, Text }: Table, scene: Scene, place: PlaceView): RenderElement {
  const name = `${place.isHere ? '● ' : ''}${place.id}`
  const press = scene.press(pressGroup({ kind: 'place', id: place.id }))
  if (!Svg) return <Button key={`place:${place.id}`} plain label={`${name} ${place.actions.length}`} onPress={press} />
  return (
    <Button key={`place:${place.id}`} plain label={`${place.id}${place.isHere ? ', here now' : ''}, ${ticksInWords(place.actions)}`} onPress={press}>
      <Box flexDirection="column" width={PLACE_CELLS} paddingX="xs" overflow="hidden" backgroundColor={place.isHere ? OPENED_FILL : CARD_FILL}>
        <Box gap={GAP_CELLS}>
          <Box flexGrow={1} flexShrink={1} minWidth={0}>
            <Text wrap="truncate-end" weight={place.isHere ? 'semibold' : 'regular'}>{name}</Text>
          </Box>
          <Text dimColor tabular>{`${place.actions.length}`}</Text>
        </Box>
        <Svg source={pips(place.actions)} alt={ticksInWords(place.actions)} height={PIPS_HEIGHT} />
      </Box>
    </Button>
  )
}

function places(table: Table, scene: Scene): RenderElement {
  const { Box, Text } = table
  const visited = placesOf(scene.journal)
  return (
    <Box gap={GAP_CELLS} flexWrap="wrap">
      {visited.map(place => placeCard(table, scene, place))}
      {visited.length === 0 && <Text dimColor>It has not been anywhere yet.</Text>}
    </Box>
  )
}

function scoreTile({ Box, Button, Svg, Text }: Table, scene: Scene, score: ScoreView, width: number): RenderElement {
  const press = scene.press(pressGroup({ kind: 'score', id: score.id }))
  const label = `${score.count} ${score.words}`
  if (!Svg) return <Button key={`score:${score.id}`} plain label={label} onPress={press} />
  const color = score.id === 'failed' ? FAILED.color : score.id === 'asked' ? 'warning' : score.id === 'learned' ? 'text' : KINDS[score.id].color
  return (
    <Button key={`score:${score.id}`} plain label={label} onPress={press}>
      <Box flexDirection="column" width={width} paddingX="xs" overflow="hidden" backgroundColor={CARD_FILL}>
        <Text size="title" weight="semibold" tabular color={score.count ? color : 'inactive'}>{`${score.count}`}</Text>
        <Text size="caption" dimColor wrap="truncate-end">{score.words}</Text>
      </Box>
    </Button>
  )
}

function scoreboard(table: Table, scene: Scene): RenderElement {
  const { Box, Svg, Text } = table
  const scores = scoresOf(scene.journal)
  const percent = percentDone(scene.journal)
  const width = Math.max(NARROWEST_TILE, Math.floor((scene.columns - RING_CELLS) / scores.length) - GAP_CELLS)
  return (
    <Box gap={GAP_CELLS} alignItems="center" flexWrap="wrap">
      <Box flexDirection="column" alignItems="center" width={RING_CELLS}>
        {Svg && <Svg source={ring(percent)} alt={`${percent}% of the steps are done`} width={RING_SIZE} height={RING_SIZE} />}
        <Text size="caption" tabular>{`${percent}%`}</Text>
      </Box>
      {scores.map(score => scoreTile(table, scene, score, width))}
    </Box>
  )
}

function planRow({ Box, Button, Svg, Text }: Table, scene: Scene, step: StepView): RenderElement {
  const isCurrent = step.status === 'in_progress'
  const { glyph } = STATUS_MARKS[step.status]
  return (
    <Button key={`list:${step.id}`} plain label={stepLine(step)} onPress={scene.press(pressGroup({ kind: 'step', id: step.id }))}>
      {Svg && (
        <Box width={scene.columns} gap={GAP_CELLS}>
          <Text dimColor={step.status === 'pending'} {...(step.status === 'completed' ? { color: 'success' } : isCurrent ? { color: 'suggestion' } : {})}>{glyph}</Text>
          <Box flexGrow={1} flexShrink={1} minWidth={0} gap={GAP_CELLS}>
            <Text wrap="truncate-end" maxLines={1} weight={isCurrent ? 'semibold' : 'regular'} dimColor={step.status === 'pending'}>{step.title}</Text>
            {step.failures > 0 && <Text color="error">{failureMark(step).trim()}</Text>}
          </Box>
          {step.learned !== '' && (
            <Box width={Math.floor(scene.columns * LEARNED_SHARE)} flexShrink={0}>
              <Text dimColor wrap="truncate-end" maxLines={1}>{step.learned}</Text>
            </Box>
          )}
          <Text dimColor tabular>{`${step.actions.length || ''}`}</Text>
        </Box>
      )}
    </Button>
  )
}

function plan(table: Table, scene: Scene): RenderElement {
  const { Box, Text } = table
  const { journal, isWorking } = scene
  const steps = stepsOf(journal)
  const facts = [
    ['You asked', journal.goal],
    [isWorking ? 'Now' : 'Outcome', standingOf(journal, isWorking).sentence],
    ['Just learned', journal.learned],
  ] as const
  return (
    <Box flexDirection="column">
      {steps.map(step => planRow(table, scene, step))}
      {steps.length === 0 && <Text dimColor>No steps yet.</Text>}
      {facts.map(([name, words]) =>
        words ? (
          <Text wrap="wrap" maxLines={2}>
            <Text dimColor>{`${name}: `}</Text>
            {words}
          </Text>
        ) : null,
      )}
    </Box>
  )
}

export function learnedList({ Box, Button, Text }: Table, scene: Scene): RenderElement {
  const learned = stepsOf(scene.journal).filter(step => step.learned)
  return (
    <Box flexDirection="column">
      {learned.map(step => (
        <Button key={`learned:${step.id}`} plain label={`${step.learned} (${stepLine(step)})`} onPress={scene.press(pressGroup({ kind: 'step', id: step.id }))} />
      ))}
      {learned.length === 0 && <Text dimColor>Nothing yet.</Text>}
    </Box>
  )
}

export const DRAWINGS: Record<Exclude<AgentMapView, 'map'>, Drawing> = {
  plan,
  timeline: (table, scene) => lanes(table, scene, TIMELINE_LANES),
  places,
  scoreboard,
  branches,
}
