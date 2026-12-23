import type { RenderElement } from 'claude-code'

import type { AgentMapAction, AgentMapView } from '../types'
import { pressGroup, pressMark } from './drill'
import { BRANCH_HEIGHT, PIPS_HEIGHT, branch, colorOf, pips } from './pictures'
import { CARD_FILL, GAP_CELLS, OPENED_FILL, failureMark, stepLine } from './scene'
import type { Scene, Table } from './scene'
import { FAILED, KINDS, KIND_ORDER, STATUS_MARKS, actionsOf, placesOf, standingOf, stepsOf } from './view'
import type { PlaceView, StepView } from './view'

type Lane = { name: string; holds: (action: AgentMapAction) => boolean }
type Drawing = (table: Table, scene: Scene) => RenderElement

const LANE_NAME_CELLS = 9
const MARK_CELLS = 2
const MARK_FILL_CELLS = 1.7
const MARK_FILL_ROWS = 0.8
const MARK_INK = '#111111'
const BRANCH_CELLS = 3
const PLACE_CELLS = 19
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
              <Button key={`segment:${index}:${step.id}`} plain label={step.title} onPress={scene.press(pressGroup({ kind: 'step', id: step.id }))}>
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
  earlier > 0 ? <Text size="caption" dimColor>… earlier</Text> : null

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
  if (!Svg) return <Button key={`place:${place.id}`} plain label={name} onPress={press} />
  return (
    <Button key={`place:${place.id}`} plain label={place.id} onPress={press}>
      <Box flexDirection="column" width={PLACE_CELLS} paddingX="xs" overflow="hidden" backgroundColor={place.isHere ? OPENED_FILL : CARD_FILL}>
        <Text wrap="truncate-end" weight={place.isHere ? 'semibold' : 'regular'}>{name}</Text>
        <Svg source={pips(place.actions)} alt={place.id} height={PIPS_HEIGHT} />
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

export const DRAWINGS: Record<Exclude<AgentMapView, 'map'>, Drawing> = {
  plan,
  timeline: (table, scene) => lanes(table, scene, TIMELINE_LANES),
  places,
  branches,
}
