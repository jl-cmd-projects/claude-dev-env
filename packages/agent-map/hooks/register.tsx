import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { AgentMapDrill } from '../types'
import { SENTENCE_LIMIT, attemptOf, helperOf, helperStarted, isDrawn, kindAtEnd, kindAtStart, labelOf, outcomeOf, placeOf, planChange, questionOf } from './calls'
import type { ToolAnswer, ToolCall } from './calls'
import { drawMap } from './draw'
import { CLOSED } from './drill'
import { LEARNED_LIMIT, record } from './journal'
import type { JournalEvent } from './journal'
import { closingQuestion, finding, firstSentence, intention, requestWords } from './plain'
import { boundedHead } from './redact'
import type { Press } from './scene'
import { EMPTY_JOURNAL } from './steps'
import { safeLine } from './text'
import { hasContent } from './view'

const journal = atom({ plugin: 'agent-map', key: 'journal' } as const, EMPTY_JOURNAL, { shape: 'journal-5' })
const drill = atom({ plugin: 'agent-map', key: 'drill' } as const, CLOSED, { shape: 'drill-8' })

const REQUEST_LIMIT = 500
const HELPER_NAME_LIMIT = 90
const AUTOMATED_ORIGINS = new Set<string>(['task-notification', 'scheduled-trigger', 'peer', 'peer-send-message', 'plugin', 'auto-continuation'])
const WAITING_WORDS: Record<string, string> = { 'permission prompt': 'Permission needed', 'input needed': 'Your answer is needed' }
const WAITING_FOR_ANYTHING = 'Waiting for you'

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
    const isCommand = e.command !== undefined
    const words = requestWords(boundedHead(e.text), isCommand)
    await apply($, { kind: 'prompted', goal: firstSentence(words, SENTENCE_LIMIT), request: safeLine(words, REQUEST_LIMIT), isCommand })
    return next(e)
  })

  on('turn.start', async ($, e, next) => {
    if (e.agentId === undefined) await apply($, { kind: 'turnStarted' })
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    const isAnswered = e.reason === 'answer'
    if (e.agentId !== undefined) {
      await apply($, { kind: 'helperEnded', helperId: e.agentId, outcome: isAnswered ? 'passed' : 'stopped' })
      return next(e)
    }
    const question = isAnswered ? closingQuestion(e.answer, SENTENCE_LIMIT) : ''
    await apply($, { kind: 'turnEnded', isAnswered, question })
    return next(e)
  })

  on('classic.Stop', async ($, e, next) => {
    for (const task of e.background_tasks ?? []) {
      const name = safeLine(task.description, HELPER_NAME_LIMIT)
      if (name) await apply($, { kind: 'helperNamed', helperId: task.id, name })
    }
    return next(e)
  })

  on('session.state', async ($, e, next) => {
    const waitingFor = e.status === 'waiting' ? (WAITING_WORDS[e.waitingFor ?? ''] ?? WAITING_FOR_ANYTHING) : ''
    await apply($, { kind: 'waited', on: waitingFor })
    return next(e)
  })

  on('session.append', { door: 'response' }, async ($, e, next) => {
    const said = e.agentId === undefined ? e.message.content.map(block => (block.type === 'text' ? block.text : '')).join('\n') : ''
    const event = { kind: 'said', intention: intention(said, SENTENCE_LIMIT), learned: finding(said, LEARNED_LIMIT) } as const
    if (event.intention || event.learned) await apply($, event)
    return next(e)
  })

  on('agent.spawn', async ($, e, next) => {
    const spawned = await next(e)
    if (spawned.agentId) {
      const name = safeLine(e.description, HELPER_NAME_LIMIT)
      await apply($, { kind: 'helperStarted', helperId: spawned.agentId, callId: e.tool_use_id, parentId: e.parentAgentId ?? '', name })
    }
    return spawned
  })

  on('tool.call', async ($, e, next) => {
    const call = e as unknown as ToolCall
    const question = questionOf(call)
    if (question) {
      await apply($, { kind: 'asked', question })
      return next(e).finally(() => apply($, { kind: 'answered' }))
    }
    if (!isDrawn(call)) {
      const answer = await next(e)
      const change = planChange(call, answer as ToolAnswer)
      if (change) await apply($, change)
      return answer
    }
    const helperId = helperOf(call)
    if (helperId) {
      await apply($, { kind: 'helperCalled', helperId })
      return next(e)
    }
    const id = e.tool_use_id
    await apply($, { kind: 'actionStarted', id, shape: kindAtStart(call), label: labelOf(call), place: placeOf(call), attempt: attemptOf(call) })
    const answer = await next(e).catch(async (error: unknown) => {
      await apply($, { kind: 'actionEnded', id, shape: kindAtStart(call), outcome: 'stopped', helperId: '' })
      throw error
    })
    const said = answer as ToolAnswer
    await apply($, { kind: 'actionEnded', id, shape: kindAtEnd(call, said), outcome: outcomeOf(said), helperId: helperStarted(said) })
    return answer
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const current = await read($, journal)
    if (e.props.hasSurvey || !hasContent(current, e.props.isWorking)) return next(e)
    const { Box, Button, Text } = $.ui.resolve(e)
    const Svg = e.surface === 'desktop' ? $.ui.resolve(e).Svg : null
    const scene = { journal: current, drill: await read($, drill), isWorking: e.props.isWorking, columns: e.props.bodyColumns, press: pressing($) }
    const below = await next(e)
    return (
      <Box flexDirection="column">
        {drawMap({ Box, Button, Text, Svg }, scene)}
        {below}
      </Box>
    )
  })
}
