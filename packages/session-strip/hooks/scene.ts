import type { Elements } from 'claude-code'

import type { Drill, Journal } from '../types'
import type { Seen } from './view.ts'

export type Table = Pick<Elements['terminal'], 'Box' | 'Button' | 'Text'> & { Svg: Elements['desktop']['Svg'] | null }
export type Press = (next: (drill: Drill) => Drill) => () => Promise<unknown>
export type Scene = Seen & { journal: Journal; drill: Drill; columns: number; press: Press }

export const GAP_CELLS = 1
export const CARD_FILL = '#80808022'
