import type { AgentMapAction } from '../types'
import { FAILED, KINDS } from './view'

export const TILE_HEIGHT = 24
export const ICON_SIZE = 16

export type Focus = 'none' | 'lit' | 'faded'
type Icon = 'look' | 'change' | 'run' | 'helper' | 'failed'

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
const STYLE = '<style>.live{animation:live 1.4s ease-in-out infinite}@keyframes live{50%{opacity:.35}}@media (prefers-reduced-motion:reduce){.live{animation:none}}</style>'

export const colorOf = (action: AgentMapAction): string => (action.outcome === 'failed' ? FAILED.color : KINDS[action.kind].color)
const liveClass = (action: AgentMapAction): string => (action.outcome === 'running' ? ' class="live"' : '')
const picture = (width: number, height: number, body: string, shape = `width="${width}" height="${height}"`): string =>
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} ${height}" ${shape}>${STYLE}${body}</svg>`

const iconOf = (action: AgentMapAction): Icon => (action.outcome === 'failed' ? 'failed' : action.kind)

const drawnIcon = (icon: Icon, color: string, x: number, y: number): string =>
  `<g transform="translate(${x} ${y})" color="${color}" fill="none" stroke="${color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${ICONS[icon]}</g>`

export const icon = (action: AgentMapAction): string => picture(ICON_SIZE, ICON_SIZE, drawnIcon(iconOf(action), colorOf(action), 0, 0))

const leadSign = (action: AgentMapAction): string => drawnIcon(iconOf(action), ICON_INK, (LEAD_WIDTH - ICON_SIZE) / 2, (TILE_HEIGHT - ICON_SIZE) / 2)

const STACK_OFFSET = 4

export const STACK_WIDTH = LEAD_WIDTH + STACK_OFFSET

export function stackTile(actions: readonly AgentMapAction[], focus: Focus): string {
  const first = actions.find(action => action.outcome === 'running') ?? actions[0]
  if (!first) return ''
  const opacity = focus === 'faded' ? FADED_OPACITY : 1
  const plate = (x: number, strength: number): string =>
    `<rect x="${x}" y="${TILE_INSET}" width="${LEAD_WIDTH - TILE_INSET * 2}" height="${TILE_HEIGHT - TILE_INSET * 2}" rx="${TILE_ROUNDING}" fill="${colorOf(first)}" opacity="${strength}"/>`
  const body = plate(TILE_INSET + STACK_OFFSET, FOLLOWER_OPACITY) + plate(TILE_INSET, 1) + leadSign(first)
  return picture(STACK_WIDTH, TILE_HEIGHT, `<g opacity="${opacity}"><g${liveClass(first)}>${body}</g></g>`)
}

export const tileWidth = (isLead: boolean): number => (isLead ? LEAD_WIDTH : FOLLOWER_WIDTH)

export function tile(action: AgentMapAction, isLead: boolean, focus: Focus): string {
  const width = tileWidth(isLead)
  const across = width - TILE_INSET * 2
  const down = TILE_HEIGHT - TILE_INSET * 2
  const opacity = focus === 'faded' ? FADED_OPACITY : focus === 'lit' || isLead ? 1 : FOLLOWER_OPACITY
  const ground = `<rect x="${TILE_INSET}" y="${TILE_INSET}" width="${across}" height="${down}" rx="${TILE_ROUNDING}" fill="${colorOf(action)}"/>`
  const mark = isLead ? leadSign(action) : ''
  return picture(width, TILE_HEIGHT, `<g opacity="${opacity}"><g${liveClass(action)}>${ground}${mark}</g></g>`)
}
