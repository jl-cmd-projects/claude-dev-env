import { expect, test } from 'claude-code/testing'

import type { Journal } from '../types'
import { record } from './journal.ts'
import type { JournalEvent } from './journal.ts'
import { labelRequest, labelsFrom } from './labels.ts'
import { movesOf } from './moves.ts'
import { EMPTY_JOURNAL } from './steps.ts'
import { doingOf, goalOf } from './view.ts'

const REQUEST = 'Make the sign in page remember people for a week'
const SECRET = 'password: Zq7canary'
const WORDS = {
  adds: 'Sign in that lasts all week without asking again',
  moves: [
    { label: 'Find the lost visits', steps: [1] },
    { label: 'Keep people signed in', steps: [2] },
    { label: 'Try signing in', steps: [3] },
  ],
  now: 'Fixing the sign in page',
  steps: [{ number: 2, label: 'Keep people signed in' }],
  learned: 'The page forgets people after an hour',
  group: 'Fix sign in',
  isNewGroup: false,
}

const run = (...events: JournalEvent[]): Journal => events.reduce(record, EMPTY_JOURNAL)
const asked = (request = REQUEST): JournalEvent => ({ kind: 'prompted', goal: request, request, isCommand: false })
const planned = (...titles: string[]): JournalEvent => ({ kind: 'planned', items: titles.map((title, at) => ({ title, status: at === 0 ? 'in_progress' : 'pending' })) })
const PLAN = run(asked(), planned('Read auth.ts', 'Extend the session cookie', 'Run the login tests'))
const questionOn = (journal: Journal) => ({ journal, batch: [], finishedStepId: '' })
const heard = (journal: Journal, reply: unknown) => labelsFrom(typeof reply === 'string' ? reply : JSON.stringify(reply), questionOn(journal))

function worded(journal: Journal, reply: unknown): Journal {
  const labels = heard(journal, reply)
  return labels ? record(journal, labels) : journal
}

test('the goal, the current work and the moves take the words given, cut to their limits', () => {
  const journal = worded(PLAN, `Here you go: ${JSON.stringify(WORDS)}`)
  expect(goalOf(journal).split(' ').length <= 6 && goalOf(journal).startsWith('Sign in that lasts')).toBe(true)
  expect(doingOf(journal)).toBe('Fixing sign in page')
  expect(movesOf(journal, true).map(move => move.label)).toEqual(['Find lost visits', 'Keep people signed', 'Try signing in'])
  expect(movesOf(journal, true).map(move => move.steps.length)).toEqual([1, 1, 1])
  expect(journal.steps[1]?.short).toBe('Keep people signed')
})

test('words that name nothing are dropped, and the row keeps its own', () => {
  const vague = { ...WORDS, adds: '', now: 'Working on it', group: 'Setup', learned: '', steps: [{ number: 1, label: 'Checking' }], moves: WORDS.moves.map(move => ({ ...move, label: 'Checking it works' })) }
  const journal = worded(PLAN, vague)
  expect([goalOf(journal), doingOf(journal), movesOf(journal, true)]).toEqual([goalOf(PLAN), doingOf(PLAN), movesOf(PLAN, true)])
  expect(journal.steps.map(step => step.short)).toEqual(['', '', ''])
})

test('words once given stay, and moves come whole or not at all', () => {
  const journal = worded(PLAN, WORDS)
  const renamed = { ...WORDS, steps: [{ number: 2, label: 'Lengthen the visit' }], moves: WORDS.moves.map(move => ({ ...move, label: 'Mend the visits' })) }
  const again = worded(journal, renamed)
  expect([again.moves, again.steps]).toEqual([journal.moves, journal.steps])
  const partly = { ...WORDS, moves: WORDS.moves.map((move, at) => (at === 1 ? { ...move, label: '' } : move)) }
  expect(worded(PLAN, partly).moves).toEqual([])
})

test('a reply that is no record changes nothing, and wrong types are left out', () => {
  for (const reply of ['', 'I cannot help with that', '[1, 2]', '{"adds":']) expect(heard(PLAN, reply)).toBe(null)
  const journal = worded(PLAN, { adds: 7, moves: 'none', now: null, steps: [null, { number: 99, label: 'Fix sign in' }], learned: {}, group: [] })
  expect([goalOf(journal), doingOf(journal), movesOf(journal, true)]).toEqual([goalOf(PLAN), doingOf(PLAN), movesOf(PLAN, true)])
})

test('words that come back after a new request are dropped', () => {
  const labels = heard(PLAN, WORDS)
  const next = record(PLAN, asked('Write the release notes for the new version'))
  expect(labels && record(next, labels)).toEqual(next)
})

test('a secret goes neither to the model nor from its reply to the record', () => {
  const request = labelRequest(questionOn(run(asked(`Sign in with ${SECRET}`), planned(`Use ${SECRET}`))))
  expect(JSON.stringify(request).includes('Zq7canary')).toBe(false)
  const reply = { ...WORDS, adds: SECRET, now: `Using ${SECRET}`, learned: SECRET, group: SECRET, steps: [{ number: 1, label: SECRET }] }
  expect(JSON.stringify(heard(PLAN, reply)).includes('Zq7canary')).toBe(false)
})

test('only steps with no short words yet are sent to be named', () => {
  const [first, second] = [labelRequest(questionOn(PLAN)), labelRequest(questionOn(worded(PLAN, WORDS)))]
  expect(String(first.prompt).includes('Steps to label: 1, 2, 3')).toBe(true)
  expect(String(second.prompt).includes('Steps to label: 1, 3')).toBe(true)
})
