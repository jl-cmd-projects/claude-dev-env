import type { Elements } from 'claude-code'

import type { AgentMapDrill, AgentMapJournal } from '../types'
import { FAILED, STATUS_MARKS } from './view'
import type { StepView } from './view'

export type Table = Pick<Elements['terminal'], 'Box' | 'Button' | 'Text'> & { Svg: Elements['desktop']['Svg'] | null }
export type Press = (next: (drill: AgentMapDrill) => AgentMapDrill) => () => Promise<unknown>
export type Scene = { journal: AgentMapJournal; drill: AgentMapDrill; isWorking: boolean; columns: number; press: Press }

export const GAP_CELLS = 1
export const OPENED_FILL = '#80808033'
export const CARD_FILL = '#80808022'

export const failureMark = (step: StepView): string => (step.failures ? ` ${FAILED.glyph}${step.failures}` : '')
export const stepLine = (step: StepView): string => `${STATUS_MARKS[step.status].glyph} ${step.title}${failureMark(step)}`
