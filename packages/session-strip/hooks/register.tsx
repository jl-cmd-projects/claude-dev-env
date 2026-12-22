import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import { EMPTY, isFromPerson, questionAsked, reduce, taskEvent, view } from './strip'
import type { Event, ToolCall } from './strip'

const state = atom({ plugin: 'session-strip', key: 'state' } as const, EMPTY, { shape: 'state-1' })

const apply = ($: EngineInterface, event: Event) => update($, state, current => reduce(current, event))

export const register: Register = on => {
  on('tool.call', async ($, e, next) => {
    const call = e as unknown as ToolCall
    const question = questionAsked(call)
    if (question) {
      await apply($, { kind: 'asked', question })
      const answered = await next(e)
      await apply($, { kind: 'answered' })
      return answered
    }
    const ran = await next(e)
    const event = 'deny' in ran ? null : taskEvent(call, ran.result)
    if (event) await apply($, event)
    return ran
  })

  on('prompt.submit', async ($, e, next) => {
    if (isFromPerson((e as { origin?: { kind?: string } }).origin?.kind)) await apply($, { kind: 'replied' })
    return next(e)
  })

  on('turn.start', async ($, e, next) => {
    if (e.agentId === undefined) await apply($, { kind: 'started' })
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    if (e.agentId === undefined) await apply($, { kind: 'finished', answer: e.answer, reason: e.reason })
    return next(e)
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (e.props.hasSurvey) return next(e)
    const { Box, Text } = $.ui.resolve(e)
    const lines = view(await read($, state), e.props.isWorking, e.props.maxRows)
    const below = await next(e)

    return (
      <Box flexDirection="column">
        {lines.map(line => (
          <Text bold={line.tone === 'headline'} dimColor={line.tone === 'step'}>
            {line.text}
          </Text>
        ))}
        {below}
      </Box>
    )
  })
}
