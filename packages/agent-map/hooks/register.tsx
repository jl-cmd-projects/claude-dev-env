import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { AgentMapDrill } from '../types'
import { drawMap } from './draw'
import { CLOSED } from './drill'
import { EMPTY_JOURNAL, record } from './journal'
import type { JournalEvent } from './journal'
import { closingQuestion } from './plain'
import type { Press } from './scene'
import { safeLine } from './text'
import { hasContent } from './view'

const journal = atom({ plugin: 'agent-map', key: 'journal' } as const, EMPTY_JOURNAL, { shape: 'journal-5' })
const drill = atom({ plugin: 'agent-map', key: 'drill' } as const, CLOSED, { shape: 'drill-8' })

const REQUEST_LIMIT = 500
const SENTENCE_LIMIT = 130
const AUTOMATED_ORIGINS = new Set<string>(['task-notification', 'scheduled-trigger', 'peer', 'peer-send-message', 'plugin', 'auto-continuation'])

const apply = ($: EngineInterface, event: JournalEvent) => update($, journal, current => record(current, event))
const pressing = ($: EngineInterface): Press => (next: (current: AgentMapDrill) => AgentMapDrill) => () => update($, drill, next)

export const register: Register = on => {
  on('session.end', async ($, e, next) => {
    await update($, journal, () => EMPTY_JOURNAL)
    await update($, drill, () => CLOSED)
    return next(e)
  })

  on('prompt.submit', async ($, e, next) => {
    if (AUTOMATED_ORIGINS.has(e.origin.kind) || e.isMeta) return next(e)
    await apply($, { kind: 'prompted', request: safeLine(e.text, REQUEST_LIMIT), isCommand: e.command !== undefined })
    return next(e)
  })

  on('turn.start', async ($, e, next) => {
    if (e.agentId === undefined) await apply($, { kind: 'turnStarted' })
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    const isAnswered = e.reason === 'answer'
    if (e.agentId !== undefined) return next(e)
    const question = isAnswered ? closingQuestion(e.answer, SENTENCE_LIMIT) : ''
    await apply($, { kind: 'turnEnded', question })
    return next(e)
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const current = await read($, journal)
    if (e.props.hasSurvey || !hasContent(current, e.props.isWorking)) return next(e)
    const { Box, Button, Text } = $.ui.resolve(e)
    const Svg = e.surface === 'desktop' ? $.ui.resolve(e).Svg : null
    const scene = { journal: current, drill: await read($, drill), press: pressing($) }
    const below = await next(e)
    return (
      <Box flexDirection="column">
        {drawMap({ Box, Button, Text, Svg }, scene)}
        {below}
      </Box>
    )
  })
}
