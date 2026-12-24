import { atom, update } from 'claude-code'
import type { EngineInterface } from 'claude-code'

import { SENTENCE_LIMIT, attemptOf, helperOf, helperStarted, isDrawn, kindAtEnd, kindAtStart, labelOf, outcomeOf, placeOf, planChange, questionOf } from './calls.ts'
import type { ToolAnswer, ToolCall } from './calls.ts'
import { record } from './journal.ts'
import type { JournalEvent } from './journal.ts'
import { closingQuestion, finding, firstSentence, intention, requestWords } from './plain.ts'
import { EMPTY_JOURNAL } from './steps.ts'
import { isFromPerson } from './strip.ts'
import { safeLine } from './text.ts'

type Prompt = { text: string; origin?: { kind?: string }; isMeta?: boolean; command?: unknown }
type Ending = { answer: string; reason: string; agentId?: string }

const journal = atom({ plugin: 'session-strip', key: 'journal' } as const, EMPTY_JOURNAL, { shape: 'journal-1' })

const REQUEST_LIMIT = 500
const HELPER_NAME_LIMIT = 90
const LEARNED_LIMIT = 140
const CONTINUED_BY_ITSELF = 'auto-continuation'

export async function note($: EngineInterface, event: JournalEvent): Promise<void> {
  await update($, journal, current => record(current, event))
}

export async function forget($: EngineInterface): Promise<void> {
  await update($, journal, () => EMPTY_JOURNAL)
}

export async function notePrompt($: EngineInterface, prompt: Prompt): Promise<void> {
  const origin = prompt.origin?.kind
  if (!isFromPerson(origin) || origin === CONTINUED_BY_ITSELF || prompt.isMeta) return
  const isCommand = prompt.command !== undefined
  const words = requestWords(prompt.text, isCommand)
  await note($, { kind: 'prompted', goal: firstSentence(words, SENTENCE_LIMIT), request: safeLine(words, REQUEST_LIMIT), isCommand })
}

export async function noteEnding($: EngineInterface, { answer, reason, agentId }: Ending): Promise<void> {
  const isAnswered = reason === 'answer'
  if (agentId !== undefined) await note($, { kind: 'helperEnded', helperId: agentId, outcome: isAnswered ? 'passed' : 'stopped' })
  else await note($, { kind: 'turnEnded', isAnswered, question: isAnswered ? closingQuestion(answer, SENTENCE_LIMIT) : '' })
}

export async function noteHelperNames($: EngineInterface, tasks: readonly { id: string; description?: unknown }[]): Promise<void> {
  for (const task of tasks) {
    const name = safeLine(task.description, HELPER_NAME_LIMIT)
    if (name) await note($, { kind: 'helperNamed', helperId: task.id, name })
  }
}

export async function noteWords($: EngineInterface, content: readonly { type: string; text?: unknown }[]): Promise<void> {
  const said = content.map(block => (block.type === 'text' ? String(block.text) : '')).join('\n')
  const event = { kind: 'said', intention: intention(said, SENTENCE_LIMIT), learned: finding(said, LEARNED_LIMIT) } as const
  if (event.intention || event.learned) await note($, event)
}

export async function noteCall<Answer>($: EngineInterface, call: ToolCall, run: () => Promise<Answer>): Promise<Answer> {
  const question = questionOf(call)
  if (question) {
    await note($, { kind: 'asked', question })
    return run().finally(() => note($, { kind: 'answered' }))
  }
  if (!isDrawn(call)) {
    const answer = await run()
    const change = planChange(call, answer as ToolAnswer)
    if (change) await note($, change)
    return answer
  }
  const helperId = helperOf(call)
  if (helperId) {
    await note($, { kind: 'helperCalled', helperId })
    return run()
  }
  const id = String(call.tool_use_id)
  await note($, { kind: 'actionStarted', id, shape: kindAtStart(call), label: labelOf(call), place: placeOf(call), attempt: attemptOf(call) })
  const answer = await run().catch(async (error: unknown) => {
    await note($, { kind: 'actionEnded', id, shape: kindAtStart(call), outcome: 'stopped', helperId: '' })
    throw error
  })
  const said = answer as ToolAnswer
  await note($, { kind: 'actionEnded', id, shape: kindAtEnd(call, said), outcome: outcomeOf(said), helperId: helperStarted(said) })
  return answer
}
