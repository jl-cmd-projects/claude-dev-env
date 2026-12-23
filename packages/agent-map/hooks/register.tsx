import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'

import type { AgentMapJournal } from '../types'
import { drawMap } from './draw'

const EMPTY_JOURNAL: AgentMapJournal = { hasRequest: false }
const journal = atom({ plugin: 'agent-map', key: 'journal' } as const, EMPTY_JOURNAL, { shape: 'journal-5' })

const AUTOMATED_ORIGINS = new Set<string>(['task-notification', 'scheduled-trigger', 'peer', 'peer-send-message', 'plugin', 'auto-continuation'])

export const register: Register = on => {
  on('session.end', async ($, e, next) => {
    await update($, journal, () => EMPTY_JOURNAL)
    return next(e)
  })

  on('prompt.submit', async ($, e, next) => {
    if (AUTOMATED_ORIGINS.has(e.origin.kind) || e.isMeta) return next(e)
    await update($, journal, () => ({ hasRequest: e.text.trim() !== '' }))
    return next(e)
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const { hasRequest } = await read($, journal)
    if (e.props.hasSurvey || !hasRequest || !e.props.isWorking) return next(e)
    const { Box, Text } = $.ui.resolve(e)
    const below = await next(e)
    return (
      <Box flexDirection="column">
        {drawMap({ Box, Text })}
        {below}
      </Box>
    )
  })
}
