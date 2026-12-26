import { atom, read, update } from 'claude-code'
import type { EngineInterface } from 'claude-code'

import type { Journal, Step } from '../types'
import { LEARNED_LIMIT, QUESTION_LIMIT, SENTENCE_LIMIT, attemptOf, helperOf, helperStarted, isDrawn, isTurnedDown, kindAtEnd, kindAtStart, labelOf, outcomeOf, placeOf, questionOf, reasonOf, targetOf } from './calls.ts'
import type { Folders, Listed, PlanChange, ToolAnswer, ToolCall } from './calls.ts'
import { record, stuckOn } from './journal.ts'
import type { JournalEvent } from './journal.ts'
import { forgetPace, turnCloses, turnOpens, wordAfter } from './labeller.ts'
import { closingQuestion, finding, intention, isNamedAfterItsWork, isUnclearAsk, requestWords, wantedSentence } from './plain.ts'
import { EMPTY_JOURNAL, isSetAside, isTask, planIn, taskStepId } from './steps.ts'
import { isFromPerson, nameFrom } from './strip.ts'
import { safeLine } from './text.ts'

type Prompt = { text: string; origin?: { kind?: string }; isMeta?: boolean; command?: { args: string }; turnId?: string }
type Held = { text: string; args?: string; request: Extract<JournalEvent, { kind: 'prompted' }> | null }
type Row = { uuid: string; message: { content: readonly { type: string; text?: unknown }[] } }
type Ending = { answer: string; reason: string; agentId?: string }
type Spawn = { tool_use_id: string; description: string; parentAgentId?: string; resume?: object }
type Request = { asker: string; tool: string; label: string; target: string; folders: Folders }
type Task = { id: string; type?: string; description?: string; command?: string }

const journal = atom({ plugin: 'session-strip', key: 'journal' } as const, EMPTY_JOURNAL, { shape: 'journal-2' })

const REQUEST_LIMIT = 500
const HELPER_NAME_LIMIT = 90
const NOT_A_REQUEST = new Set(['auto-continuation', 'observer', 'observer-activity'])
const SHELL_OUTPUT = '<bash-'
const COMMAND_TURN = /^<command-message>[^<]*<\/command-message>\n<command-name>[^<]*<\/command-name>(?:\n<command-args>([\s\S]*)<\/command-args>)?$/
const TASKS_WITHOUT_HELPERS = new Set(['shell', 'monitor', 'MCP task'])
const wordsRead = new Set<string>()
const begun = new Map<string, boolean>()
let entering: Held | null = null
let queued: readonly Held[] = []
let requests: readonly Request[] = []
let waiting = ''

export async function recorded($: EngineInterface): Promise<Journal> {
  return read($, journal)
}

async function save($: EngineInterface, next: (current: Journal) => Journal): Promise<Journal | void> {
  return update($, journal, next).catch((error: unknown) => $.ui.log(`record: ${error instanceof Error ? error.name : typeof error}`, { to: 'debug' }))
}

export async function note($: EngineInterface, event: JournalEvent): Promise<void> {
  let earlier = EMPTY_JOURNAL
  const later = await save($, current => record((earlier = current), event))
  if (later) wordAfter($, event, earlier, later, { read: () => read($, journal), write: labels => note($, labels) })
}

export async function plannedSteps($: EngineInterface): Promise<Listed[]> {
  return planIn(await read($, journal))
}

const PERMISSION = 'permission prompt'
const QUESTION = 'input needed'
const WAITING_WORDS: Record<string, string> = {
  [PERMISSION]: 'Permission needed',
  [QUESTION]: 'Your answer is needed',
  'sandbox request': 'Permission needed outside the sandbox',
  'worker request': 'A helper needs your permission',
  'goal proposal': 'A goal needs your approval',
}

export function noteRequest(call: ToolCall, folders: Folders): void {
  if (call.tool === 'AskUserQuestion') return
  requests = [...requests, { asker: helperOf(call), tool: String(call.tool), label: labelOf(call), target: targetOf(call, folders), folders }]
}

export function noteRun(call: ToolCall): boolean {
  const isEnded = endRequest(call)
  begun.set(String(call.tool_use_id), isEnded)
  return isEnded
}

function endRequest(call: ToolCall): boolean {
  const isBoxOf = ({ asker, tool, label, target, folders }: Request): boolean =>
    asker === helperOf(call) && tool === call.tool && label === labelOf(call) && target === targetOf(call, folders)
  const at = requests.findIndex(isBoxOf)
  requests = requests.filter((_, index) => index !== at)
  return at >= 0
}

export function noteReturn(call: ToolCall): boolean {
  const id = String(call.tool_use_id)
  const isEnded = begun.get(id) === true
  begun.delete(id)
  return !isEnded && endRequest(call)
}

export function noteWaiting(waitingFor: string | undefined): void {
  waiting = waitingFor ?? ''
  if (!waiting) requests = []
}

export function heldUpBy(): string {
  const [only, ...others] = requests
  const open = waiting === QUESTION && only ? PERMISSION : waiting
  const words = WAITING_WORDS[open] ?? ''
  return open === PERMISSION && only && others.length === 0 ? `${words}: ${only.label}` : words
}

export async function failingNow($: EngineInterface): Promise<string> {
  return stuckOn(await read($, journal))?.label ?? ''
}

export async function restorePlan($: EngineInterface, steps: readonly Step[]): Promise<void> {
  const held = await plannedSteps($)
  const items = steps.filter(step => !held.some(({ title }) => title === step.content)).map(({ content, status }) => ({ title: content, status }))
  if (items.length > 0 && held.every(isTask)) await note($, { kind: 'planned', items, isTodoList: false })
}

export async function isUnknownTask($: EngineInterface, change: PlanChange): Promise<boolean> {
  if (change.kind !== 'taskChanged' || change.status === 'deleted') return false
  return !(await read($, journal)).steps.some(({ id }) => id === taskStepId(change.id))
}

export async function hasSetAside($: EngineInterface): Promise<boolean> {
  return (await read($, journal)).steps.some(isSetAside)
}

export async function forget($: EngineInterface): Promise<void> {
  entering = null
  queued = []
  requests = []
  waiting = ''
  begun.clear()
  wordsRead.clear()
  await save($, () => EMPTY_JOURNAL)
  forgetPace()
}

function requestIn(prompt: Prompt): Held['request'] {
  const origin = prompt.origin?.kind
  if (!isFromPerson(origin) || NOT_A_REQUEST.has(origin ?? '') || prompt.isMeta) return null
  const isCommand = prompt.command !== undefined
  const words = requestWords(prompt.text, isCommand)
  const goal = wantedSentence(words, SENTENCE_LIMIT)
  return { kind: 'prompted', goal, request: safeLine(words, REQUEST_LIMIT), isCommand, isUnclear: isUnclearAsk(words, goal) || (isCommand && !isNamedAfterItsWork(prompt.text)) }
}

export async function holdPrompt<Entered extends { drop?: string }>($: EngineInterface, prompt: Prompt, enter: () => Promise<Entered>): Promise<Entered> {
  const held = { text: prompt.text, args: prompt.command?.args, request: requestIn(prompt) }
  if (prompt.turnId === undefined) entering = held
  else queued = [...queued, held]
  const entered = await enter()
  if (entering === held) {
    entering = null
    queued = [...queued, held]
  }
  if (entered.drop !== undefined) queued = queued.filter(waiting => waiting !== held)
  else if (prompt.turnId !== undefined && held.request) await note($, { kind: 'interjected', goal: held.request.goal })
  return entered
}

export async function noteTurn($: EngineInterface, text: string): Promise<void> {
  await turnOpens($).catch((error: unknown) => $.ui.log(`labels: ${error instanceof Error ? error.name : typeof error}`, { to: 'debug' }))
  const command = COMMAND_TURN.exec(text)
  const isWrapped = command !== null || text.startsWith(SHELL_OUTPUT)
  const isIts = (held: Held | null): boolean => held?.text === text || (command !== null && held?.args === (command[1] ?? ''))
  const sent = isWrapped && !isIts(entering) ? null : entering
  const started = sent ?? queued.findLast(isIts)
  entering = null
  queued = queued.filter(held => held !== started)
  if (started?.request) await note($, started.request)
  await note($, { kind: 'turnStarted' })
}

export async function noteEnding($: EngineInterface, { answer, reason, agentId }: Ending): Promise<void> {
  const isAnswered = reason === 'answer'
  if (agentId === undefined) turnCloses()
  if (agentId !== undefined) await note($, { kind: 'helperEnded', helperId: agentId, outcome: isAnswered ? 'passed' : 'stopped' })
  else await note($, { kind: 'turnEnded', isAnswered, isStopped: reason === 'aborted', question: isAnswered ? closingQuestion(answer, QUESTION_LIMIT) : '' })
}

function withLostHelpersEnded(current: Journal): Journal {
  const running = current.actions.flatMap(action => action.helpers.filter(helper => helper.isRunning))
  return running.reduce((held, { id }) => record(held, { kind: 'helperEnded', helperId: id, outcome: 'stopped' }), current)
}

const helperName = (description = '', command = ''): string => safeLine(nameFrom(description, command), HELPER_NAME_LIMIT)

export async function noteSpawn($: EngineInterface, spawn: Spawn, helperId: string | undefined): Promise<void> {
  if (helperId) await note($, { kind: 'helperStarted', helperId, callId: spawn.resume ? '' : spawn.tool_use_id, parentId: spawn.parentAgentId ?? '', name: helperName(spawn.description) })
}

export async function noteHelpers($: EngineInterface, tasks: readonly Task[] | undefined): Promise<void> {
  if (!tasks) return
  if (tasks.every(task => TASKS_WITHOUT_HELPERS.has(task.type ?? ''))) await save($, withLostHelpersEnded)
  for (const task of tasks) {
    const name = helperName(task.description, task.command)
    if (name) await note($, { kind: 'helperNamed', helperId: task.id, name })
  }
}

export async function noteWords($: EngineInterface, { uuid, message }: Row): Promise<void> {
  if (wordsRead.has(uuid)) return
  wordsRead.add(uuid)
  const said = message.content.map(block => (block.type === 'text' ? String(block.text) : '')).join('\n')
  const event = { kind: 'said', intention: intention(said, SENTENCE_LIMIT), learned: finding(said, LEARNED_LIMIT) } as const
  if (event.intention || event.learned) await note($, event)
}

export async function noteCall<Answer extends ToolAnswer>($: EngineInterface, call: ToolCall, run: () => Promise<Answer>): Promise<Answer> {
  const question = questionOf(call)
  if (question) {
    await note($, { kind: 'asked', question })
    return run().finally(() => note($, { kind: 'answered' }))
  }
  if (!isDrawn(call)) return run()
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
  const outcome = outcomeOf(answer)
  await note($, {
    kind: 'actionEnded',
    id,
    shape: kindAtEnd(call, answer),
    outcome,
    helperId: helperStarted(answer),
    isRefused: outcome === 'failed' && !begun.has(id),
    reason: outcome === 'failed' ? reasonOf(answer) : '',
  })
  if (isTurnedDown(answer) && call.agentId === undefined && outcome === 'failed') await note($, { kind: 'refused' })
  return answer
}
