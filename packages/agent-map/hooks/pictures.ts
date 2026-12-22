import type { AgentMapAction } from '../types'
import { DONE_COLOR, FAILED, KINDS, tallies } from './view'

export const PIPS_HEIGHT = 5
export const BRANCH_HEIGHT = 40
export const RING_SIZE = 42
export const TILE_HEIGHT = 24
export const ICON_SIZE = 16

export type Focus = 'none' | 'lit' | 'faded'
type Icon = 'look' | 'change' | 'run' | 'helper' | 'failed'

const PIP_SLOT = 12
const PIP_WIDTH = 10
const MOST_PIPS = 12
const STRETCHED_WIDTH = 2000
const TRACK_COLOR = '#80808040'
const LINE_COLOR = '#808080'
const BRANCH_WIDTH = 24
const TRUNK_TOP = 11
const HELPER_TOP = 31
const DOT = 6
const LEAD_WIDTH = 24
const FOLLOWER_WIDTH = 16
const TILE_INSET = 1
const TILE_ROUNDING = 5
const FOLLOWER_OPACITY = 0.55
const FADED_OPACITY = 0.28
const ICON_INK = '#ffffff'
const ICONS: Record<Icon, string> = {
  look: '<circle cx="7" cy="7" r="3.8"/><path d="M9.9 9.9l3.1 3.1"/>',
  change: '<path d="M3.4 12.6l.6-2.6 6.3-6.3 2 2-6.3 6.3z"/>',
  run: '<path d="M5.6 3.8v8.4l6.8-4.2z" fill="currentColor"/>',
  helper: '<circle cx="8" cy="5.4" r="2.3"/><path d="M3.6 12.8a4.4 4 0 0 1 8.8 0"/>',
  failed: '<path d="M4.4 4.4l7.2 7.2m0-7.2l-7.2 7.2"/>',
}
const RING_RADIUS = 17
const RING_LENGTH = 2 * Math.PI * RING_RADIUS
const STYLE = '<style>.live{animation:live 1.4s ease-in-out infinite}@keyframes live{50%{opacity:.35}}@media (prefers-reduced-motion:reduce){.live{animation:none}}</style>'

export const colorOf = (action: AgentMapAction): string => (action.outcome === 'failed' ? FAILED.color : KINDS[action.kind].color)
const liveClass = (action: AgentMapAction): string => (action.outcome === 'running' ? ' class="live"' : '')
const picture = (width: number, height: number, body: string, shape: string): string =>
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} ${height}" ${shape}>${STYLE}${body}</svg>`

const pip = (action: AgentMapAction, index: number): string =>
  `<rect${liveClass(action)} x="${index * PIP_SLOT}" y="0" width="${PIP_WIDTH}" height="${PIPS_HEIGHT}" rx="1" fill="${colorOf(action)}"/>`

export function pips(actions: readonly AgentMapAction[]): string {
  const shown = actions.slice(-MOST_PIPS)
  const width = shown.length * PIP_SLOT
  return picture(width, PIPS_HEIGHT, shown.map(pip).join(''), `width="${width}" height="${PIPS_HEIGHT}" preserveAspectRatio="xMinYMid meet"`)
}

export const ticksInWords = (actions: readonly AgentMapAction[]): string =>
  tallies(actions)
    .map(tally => `${tally.count} ${tally.words}`)
    .join(', ') || 'no actions yet'

export function branch(action: AgentMapAction): string {
  const middle = BRANCH_WIDTH / 2
  const isHelper = action.kind === 'helper'
  const trunk = `<path d="M0 ${TRUNK_TOP}H${BRANCH_WIDTH}" stroke="${LINE_COLOR}" stroke-width="2"/>`
  const back = action.outcome === 'running' ? '' : `M${middle} ${HELPER_TOP}Q${BRANCH_WIDTH} ${HELPER_TOP} ${BRANCH_WIDTH} ${TRUNK_TOP}`
  const fork = isHelper ? `<path d="M0 ${TRUNK_TOP}Q0 ${HELPER_TOP} ${middle} ${HELPER_TOP}${back}" fill="none" stroke="${KINDS.helper.color}" stroke-width="2"/>` : ''
  const top = isHelper ? HELPER_TOP : TRUNK_TOP
  const cross = action.outcome === 'failed' ? `<path d="M${middle - 3} ${top - 3}l6 6m0 -6l-6 6" stroke="#111111" stroke-width="2"/>` : ''
  const dot = `<circle${liveClass(action)} cx="${middle}" cy="${top}" r="${DOT}" fill="${colorOf(action)}"/>`
  return picture(BRANCH_WIDTH, BRANCH_HEIGHT, trunk + fork + dot + cross, `width="${STRETCHED_WIDTH}" height="${BRANCH_HEIGHT}" preserveAspectRatio="none"`)
}

export function ring(percent: number): string {
  const middle = RING_SIZE / 2
  const circle = (color: string, dash: string): string => `<circle cx="${middle}" cy="${middle}" r="${RING_RADIUS}" fill="none" stroke="${color}" stroke-width="5"${dash}/>`
  const done = circle(DONE_COLOR, ` stroke-dasharray="${(percent / 100) * RING_LENGTH} ${RING_LENGTH}" transform="rotate(-90 ${middle} ${middle})"`)
  return picture(RING_SIZE, RING_SIZE, circle(TRACK_COLOR, '') + done, `width="${RING_SIZE}" height="${RING_SIZE}"`)
}

const iconOf = (action: AgentMapAction): Icon => (action.outcome === 'failed' ? 'failed' : action.kind)

const drawnIcon = (icon: Icon, color: string, x: number, y: number): string =>
  `<g transform="translate(${x} ${y})" color="${color}" fill="none" stroke="${color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${ICONS[icon]}</g>`

export const icon = (action: AgentMapAction): string =>
  picture(ICON_SIZE, ICON_SIZE, drawnIcon(iconOf(action), colorOf(action), 0, 0), `width="${ICON_SIZE}" height="${ICON_SIZE}"`)

const COUNT_DIGIT = 8
const COUNT_BASELINE = 16.5

export const countWidth = (count: number): number => LEAD_WIDTH + String(count).length * COUNT_DIGIT + TILE_INSET * 2

export function countTile(actions: readonly AgentMapAction[], focus: Focus): string {
  const first = actions.find(action => action.outcome === 'running') ?? actions[0]
  if (!first) return ''
  const width = countWidth(actions.length)
  const opacity = focus === 'faded' ? FADED_OPACITY : 1
  const ground = `<rect x="${TILE_INSET}" y="${TILE_INSET}" width="${width - TILE_INSET * 2}" height="${TILE_HEIGHT - TILE_INSET * 2}" rx="${TILE_ROUNDING}" fill="${colorOf(first)}"/>`
  const sign = drawnIcon(iconOf(first), ICON_INK, (LEAD_WIDTH - ICON_SIZE) / 2, (TILE_HEIGHT - ICON_SIZE) / 2)
  const said = `<text x="${LEAD_WIDTH - TILE_INSET}" y="${COUNT_BASELINE}" font-family="sans-serif" font-size="12" font-weight="600" fill="${ICON_INK}">${actions.length}</text>`
  return picture(width, TILE_HEIGHT, `<g opacity="${opacity}"><g${liveClass(first)}>${ground}${sign}${said}</g></g>`, `width="${width}" height="${TILE_HEIGHT}"`)
}

export const tileWidth = (isLead: boolean): number => (isLead ? LEAD_WIDTH : FOLLOWER_WIDTH)

export function tile(action: AgentMapAction, isLead: boolean, focus: Focus): string {
  const width = tileWidth(isLead)
  const across = width - TILE_INSET * 2
  const down = TILE_HEIGHT - TILE_INSET * 2
  const opacity = focus === 'faded' ? FADED_OPACITY : focus === 'lit' || isLead ? 1 : FOLLOWER_OPACITY
  const ground = `<rect x="${TILE_INSET}" y="${TILE_INSET}" width="${across}" height="${down}" rx="${TILE_ROUNDING}" fill="${colorOf(action)}"/>`
  const mark = isLead ? drawnIcon(iconOf(action), ICON_INK, (LEAD_WIDTH - ICON_SIZE) / 2, (TILE_HEIGHT - ICON_SIZE) / 2) : ''
  return picture(width, TILE_HEIGHT, `<g opacity="${opacity}"><g${liveClass(action)}>${ground}${mark}</g></g>`, `width="${width}" height="${TILE_HEIGHT}"`)
}
