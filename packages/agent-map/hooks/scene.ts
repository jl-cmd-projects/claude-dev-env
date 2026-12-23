import type { Elements } from 'claude-code'

import type { AgentMapDrill, AgentMapJournal } from '../types'

export type Table = Pick<Elements['terminal'], 'Box' | 'Button' | 'Text'> & { Svg: Elements['desktop']['Svg'] | null }
export type Press = (next: (drill: AgentMapDrill) => AgentMapDrill) => () => Promise<unknown>
export type Scene = { journal: AgentMapJournal; drill: AgentMapDrill; isWorking: boolean; columns: number; press: Press }

export const GAP_CELLS = 1
export const CARD_FILL = '#80808022'
