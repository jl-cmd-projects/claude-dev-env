import { expect, test } from 'claude-code/testing'

import type { Journal, Move } from '../types'
import { record } from './journal.ts'
import type { JournalEvent } from './journal.ts'
import { labelRequest, labelsFrom } from './labels.ts'
import { movesOf } from './moves.ts'
import { EMPTY_JOURNAL } from './steps.ts'
import { doingOf, goalOf } from './view.ts'

const REQUEST = 'Make the sign in page remember people for a week'
const SECRET = 'password: Zq7canary'
const WORDS = {
  adds: 'Sign in that lasts all week',
  moves: [
    { label: 'Find the lost visits', steps: [1] },
    { label: 'Keep people remembered', steps: [2] },
    { label: 'Try signing in', steps: [3] },
  ],
  now: 'Fixing the sign in page',
  steps: [{ number: 2, label: 'Stretch each visit' }],
  learned: 'The page forgets people after an hour',
  group: 'Fix sign in',
  isNewGroup: false,
}

const run = (...events: JournalEvent[]): Journal => events.reduce(record, EMPTY_JOURNAL)
const asked = (request = REQUEST): JournalEvent => ({ kind: 'prompted', goal: request, request, isCommand: false })
const planned = (...titles: string[]): JournalEvent => ({ kind: 'planned', isTodoList: true, items: titles.map((title, at) => ({ title, status: at === 0 ? 'in_progress' : 'pending' })) })
const PLAN = run(asked(), planned('Read auth.ts', 'Extend the session cookie', 'Run the login tests'))
const questionOn = (journal: Journal) => ({ journal, batch: [], finishedStepId: '' })
const heard = (journal: Journal, reply: unknown, later = journal) => labelsFrom(typeof reply === 'string' ? reply : JSON.stringify(reply), questionOn(journal), later)

function worded(journal: Journal, reply: unknown, later = journal): Journal {
  const labels = heard(journal, reply, later)
  return labels ? record(later, labels) : later
}

test('the goal, the current work and the moves take the words given, cut to their limits', () => {
  const journal = worded(PLAN, `Here you go: ${JSON.stringify(WORDS)}`)
  expect(goalOf(journal)).toBe(WORDS.adds)
  expect(doingOf(journal)).toBe('Fixing sign in page')
  expect(movesOf(journal, true).map(move => move.label)).toEqual(['Find lost visits', 'Keep people remembered', 'Try signing in'])
  expect(movesOf(journal, true).map(move => move.steps.length)).toEqual([1, 1, 1])
  expect(journal.steps[1]?.short).toBe('Stretch each visit')
  const labels = labelsFrom(JSON.stringify({ ...WORDS, isNewGroup: true }), { journal: PLAN, batch: ['one'], finishedStepId: 'plan:1' }, PLAN)
  expect([labels?.batch, labels?.learnedStepId, labels?.learned, labels?.isNewStep]).toEqual([['one'], 'plan:1', WORDS.learned, true])
})

test('no filler, chat or first person reaches the row', () => {
  const chat = ["I'll need more information first", 'Thanks, that looks good', 'We should look again']
  const filler = 'Making changes|Running checks|Checking results|Writing code|Editing files|Fixing it|Planning steps|Finishing up|Preparing|Unknown|Not known|Nothing yet|None|Continuing work|Working on request|Understanding the request|Working on it|Setup|Checking|Checking it works|Explore codebase|Verify solution|Not specified|TBD|Next steps'.split('|')
  for (const said of ['', ...chat, ...filler]) {
    const journal = worded(PLAN, { ...WORDS, adds: said, now: said, moves: WORDS.moves.map(move => ({ ...move, label: said })), steps: [{ number: 2, label: said }], group: said })
    expect([said, goalOf(journal), doingOf(journal), movesOf(journal, true), journal.steps]).toEqual([said, goalOf(PLAN), doingOf(PLAN), movesOf(PLAN, true), PLAN.steps])
  }
  expect(doingOf(worded(PLAN, { ...WORDS, now: 'The sign in page' }))).toBe(doingOf(PLAN))
})

test('useful words that open like filler get through', () => {
  for (const [said, shown] of [['Working out why exports come out empty', 'Working out why exports come out'], ['Working on the checkout page', 'Working on checkout page']]) expect(worded(PLAN, { ...WORDS, now: said }).doing).toBe(shown)
  for (const label of ['Export code checks', 'Search results', 'Design changes']) expect(heard(PLAN, { ...WORDS, group: label })?.title).toBe(label)
})

test('a step the reply leaves out joins the move before it, so no later reply renames the moves', () => {
  const journal = worded(PLAN, { ...WORDS, moves: WORDS.moves.slice(0, 2) })
  expect(journal.moves.map(move => move.stepIds.length)).toEqual([1, 2])
  expect(worded(journal, WORDS).moves).toEqual(journal.moves)
})

test('a move with no steps is left out, and names already given stay when the plan grows', () => {
  const pair = run(asked(), planned('Find every use of the old name', 'Replace it'))
  const spare = worded(pair, { ...WORDS, moves: WORDS.moves.map((move, at) => ({ ...move, steps: [[1], [2], []][at] })) })
  expect(spare.moves.map(move => move.label)).toEqual(['Find lost visits', 'Keep people remembered'])
  const grown = record(spare, planned('Find every use of the old name', 'Replace it', 'Tell the team'))
  const regrown = (...cited: number[][]) => worded(grown, { ...WORDS, moves: cited.map((steps, at) => ({ label: ['Study old names', 'Swap the names', 'Tell the team'][at], steps })) }).moves
  const [first, second] = spare.moves
  for (const cited of [[[1], [2], [3]], [[2], [1], [3]], [[], [], [3]]]) expect(regrown(...cited)).toEqual([first, second, { label: 'Tell team', stepIds: [grown.steps[2]?.id] }])
  expect(regrown([3])).toEqual([first, second, { label: 'Study old names', stepIds: [grown.steps[2]?.id] }])
  const longer = record(spare, planned('Find every use of the old name', 'Replace it', 'Swap the links'))
  const pairs = worded(longer, { ...WORDS, moves: [{ label: 'Study old names', steps: [1] }, { label: 'Swap links', steps: [2, 3] }] })
  const longest = record(pairs, planned('Find every use of the old name', 'Replace it', 'Swap the links', 'Tell the team'))
  const partly = worded(longest, { ...WORDS, moves: [{ label: 'Study old names', steps: [1] }, { label: 'Trade every name', steps: [2] }, { label: 'Tell the team', steps: [4] }] })
  expect(partly.moves.map(move => move.label)).toEqual(['Find lost visits', 'Swap links', 'Tell team'])
  expect(regrown([1, 2], [3]).map(move => move.label)).toEqual(['Study old names', 'Swap names'])
})

test('work added to a plan goes under the move the reply names for it', () => {
  const start = worded(PLAN, WORDS)
  const grown = record(start, planned(...PLAN.steps.map(step => step.title), 'Write the release note', 'Tell the support team'))
  const reply = (...moves: [string, number[]][]) => worded(grown, { ...WORDS, moves: moves.map(([label, steps]) => ({ label, steps })) }).moves
  const joined = reply(['Find the lost visits', [1]], ['Keep people remembered', [2, 3]], ['Announce longer visits', [4, 5, 5, 9]])
  expect(joined.map(move => [move.label, move.stepIds.length])).toEqual([['Find lost visits', 1], ['Keep people remembered', 2], ['Announce longer visits', 2]])
  const [one, two, three] = [['Study old pages', [1]], ['Swap the cookie', [2]], ['Prove the login', [3]]] as [string, number[]][]
  const names = (moves: readonly Move[]) => moves.map(move => move.label)
  expect(reply()).toEqual(start.moves)
  expect(names(reply(one!, two!, three!))).toEqual(names(start.moves))
  for (const refused of [[['Announce longer visits', [4, 5]]], [one!, two!, three!, ['Announce longer visits', [4, 5]]], [['Study old pages', [1, 2, 3, 4, 5]], two!, three!]] as [string, number[]][][]) expect(reply(...refused)).toEqual(start.moves)
})

test('a reply names no steps once the plan changed while it was out', () => {
  const titles = ['Read auth.ts', 'Write the release note', 'Run the login tests']
  const moved = { ...planned(...PLAN.steps.map(step => step.title)), isTodoList: false } as JournalEvent
  for (const later of [moved, planned(...titles), planned(...titles.slice(0, 2)), planned(...PLAN.steps.map(step => step.title), 'Tell the team')].map(change => record(PLAN, change))) {
    const journal = worded(PLAN, WORDS, later)
    expect([journal.adds, journal.moves, journal.steps]).toEqual([WORDS.adds, [], later.steps])
  }
  const finished = record(PLAN, { kind: 'planned', isTodoList: true, items: PLAN.steps.map(({ title }) => ({ title, status: 'completed' })) })
  expect(worded(PLAN, WORDS, finished).moves.length).toBe(3)
})

test('side work done before a plan grows changes no name already given', () => {
  const start = worded(PLAN, WORDS)
  const paused = record(start, planned(...PLAN.steps.map(step => step.title)))
  const side = { ...paused, steps: [paused.steps[0]!, { ...paused.steps[0]!, id: 'side', title: 'Tidy old notes', origin: 'grouped' as const }, ...paused.steps.slice(1)] }
  const grown = record(side, planned(...PLAN.steps.map(step => step.title), 'Tell the team'))
  expect(grown.steps.map(step => step.origin)).toEqual(['plan', 'grouped', 'plan', 'plan', 'plan'])
  const moves = [['Study old pages', [1, 2]], ['Keep people remembered', [3]], ['Tell the team', [4, 5]]].map(([label, steps]) => ({ label, steps }))
  const first = worded(grown, { ...WORDS, moves })
  expect(first.moves.map(move => move.label)).toEqual(['Find lost visits', 'Keep people remembered', 'Tell team'])
  const again = record(first, planned(...PLAN.steps.map(step => step.title), 'Tell the team', 'Close the ticket'))
  const later = [['Study old pages', [1]], ['Mend the visits', [2, 3]], ['Share the news', [4, 5, 6]]].map(([label, steps]) => ({ label, steps }))
  expect(worded(again, { ...WORDS, moves: later }).moves.map(move => move.label)).toEqual(['Find lost visits', 'Keep people remembered', 'Share news'])
  const extra = { ...again, steps: [...again.steps.slice(0, 2), { ...again.steps[1]!, id: 'other', title: 'Sort old mail' }, ...again.steps.slice(2)], moves: [{ label: 'Tidy notes', stepIds: ['side'] }] }
  const apart = [['Study old pages', [1, 2]], ['Sort old mail', [3]], ['Mend the visits', [4, 5, 6, 7]]].map(([label, steps]) => ({ label, steps }))
  expect(worded(extra, { ...WORDS, moves: apart }).moves.map(move => move.label)).toEqual(['Study old pages', 'Sort old mail', 'Mend visits'])
  const sideFirst = { ...extra, steps: [extra.steps[1]!, extra.steps[2]!, extra.steps[0]!, ...extra.steps.slice(3)] }
  const joined = [['Study old notes', [1, 2]], ['Mend the visits', [3, 4, 5, 6, 7]]].map(([label, steps]) => ({ label, steps }))
  expect(worded(sideFirst, { ...WORDS, moves: joined }).moves[0]).toEqual({ label: 'Tidy notes', stepIds: ['side', 'other'] })
})

test('words the row would refuse leave room for a better reply', () => {
  const refused = worded(PLAN, { ...WORDS, adds: 'Clear reason the nightly backup runs slow', learned: '""' })
  expect([refused.adds, refused.learned]).toEqual(['', ''])
  expect(worded(PLAN, { ...WORDS, adds: 'Coupon that takes $5 off' }).adds).toBe('')
  const long = heard(PLAN, { ...WORDS, group: 'Reading sign in page', steps: [{ number: 2, label: 'Keep people signed in' }] })
  expect([long?.title, long?.shortSteps]).toEqual(['', []])
  expect(worded(PLAN, { ...WORDS, moves: WORDS.moves.map((move, at) => (at === 1 ? { ...move, label: 'Copy only changed files' } : move)) }).moves).toEqual([])
  for (const said of ['Working menu buttons on phones', 'Adds menu buttons on phones']) expect(goalOf(worded(refused, { ...WORDS, adds: said }))).toBe('Menu buttons on phones')
})

test('without a plan, a move that repeats a word or names nothing takes the plain name of its place', () => {
  const named = (...labels: string[]) => worded(run(asked()), { ...WORDS, moves: labels.map(label => ({ label, steps: [] })) })
  const shown = (...labels: string[]) => movesOf(named(...labels), true).map(move => move.label)
  const plain = shown()
  const planless = record(named('Read the notes', 'Fix button', 'Try the page'), planned('Read auth.ts', 'Extend the session cookie', 'Run the login tests'))
  expect(worded(planless, WORDS).moves).toEqual(worded(PLAN, WORDS).moves)
  expect(shown('Find lost visits', 'Keep people remembered', 'Try the page')).toEqual(['Find lost visits', 'Keep people remembered', 'Try page'])
  expect(shown('Read export code', 'Fix button', 'Test export')).toEqual(['Read export code', 'Fix button', plain[2]])
  expect(shown('Read the notes', 'Making changes', 'Try the page')).toEqual(['Read notes', plain[1], 'Try page'])
  for (const few of [['Read export code', 'Fix button'], ['Read export code', 'Fix export', 'Test export'], ['Check the login page', 'Fix button', 'Making changes']]) expect(named(...few).moves).toEqual([])
})

test('a finished plan is left out of the next request, whose moves need no steps', () => {
  const done = record(PLAN, { kind: 'planned', isTodoList: true, items: PLAN.steps.map(({ title }) => ({ title, status: 'completed' })) })
  const next = record(done, asked('Write the release notes for the new version'))
  expect(String(labelRequest(questionOn(next)).prompt).includes('Steps:\nSteps to label: none')).toBe(true)
  const working = record(next, { kind: 'actionStarted', id: 'one', shape: 'look', label: 'Read the notes', place: '', attempt: '' })
  const titled = { ...working, steps: working.steps.map(step => (step.origin === 'grouped' ? { ...step, title: 'Gather release news' } : step)) }
  const labels = ['Gather release news', 'Write version notes', 'Proofread the page']
  const journal = worded(titled, { ...WORDS, moves: labels.map(label => ({ label, steps: [1] })) })
  expect(movesOf(journal, true).map(move => move.label)).toEqual(['Gather release news', 'Write version notes', 'Proofread page'])
})

test('move names outlive the next update of a plan that replaced another', () => {
  const worked = record(PLAN, { kind: 'actionStarted', id: 'one', shape: 'look', label: 'Read the page', place: '', attempt: '' })
  const plan = planned('Extend the session cookie', 'Rewrite the login form', 'Run the login tests', 'Publish the page')
  const replaced = record(worked, plan)
  expect(replaced.steps.map(step => step.origin)).toEqual(['past', 'plan', 'plan', 'plan', 'plan'])
  expect(worded(replaced, { ...WORDS, moves: WORDS.moves.map(move => ({ ...move, steps: [1] })) }).moves).toEqual([])
  const steps = [[1], [2, 3], [4, 5]]
  const journal = worded(replaced, { ...WORDS, moves: WORDS.moves.map((move, at) => ({ ...move, steps: steps[at] })) })
  const grown = record(journal, planned('Extend the session cookie', 'Rewrite the login form', 'Run the login tests', 'Publish the page', 'Tell the team'))
  const regrown = worded(grown, { ...WORDS, moves: WORDS.moves.map((move, at) => ({ label: `Mend ${move.label}`, steps: [[1], [2, 3], [4, 5]][at] })) })
  expect(regrown.moves.map(move => move.stepIds.length)).toEqual([1, 2, 3])
  const later = worded(grown, { ...WORDS, moves: [['Swap the cookie', [2, 3]], ['Prove the login', [4, 5]], ['Tell people', [6]]].map(([label, cited]) => ({ label, steps: cited })) })
  expect(later.moves).toEqual(journal.moves)
  for (const held of [journal, record(journal, plan), regrown]) expect(movesOf(held, true).map(move => move.label)).toEqual(['Find lost visits', 'Keep people remembered', 'Try signing in'])
})

test('words once given stay, and moves come whole or not at all', () => {
  const journal = worded(PLAN, WORDS)
  const renamed = { ...WORDS, steps: [{ number: 2, label: 'Lengthen the visit' }], moves: WORDS.moves.map(move => ({ ...move, label: 'Mend the visits' })) }
  const again = worded(journal, renamed)
  expect([again.moves, again.steps]).toEqual([journal.moves, journal.steps])
  expect(goalOf(worded(journal, { ...WORDS, adds: 'A longer visit' }))).toBe(goalOf(journal))
  expect(worded(PLAN, { ...WORDS, adds: 'Fixing the sign in page' }).adds).toBe('')
  const partly = { ...WORDS, moves: WORDS.moves.map((move, at) => (at === 1 ? { ...move, label: '' } : move)) }
  expect(worded(PLAN, partly).moves).toEqual([])
})

test('a reply that is no record changes nothing, and wrong types are left out', () => {
  for (const reply of ['', 'I cannot help with that', '[1, 2]', '{"adds":']) expect(heard(PLAN, reply)).toBe(null)
  const journal = worded(PLAN, { adds: 7, moves: 'none', now: null, steps: [null, { number: 99, label: 'Fix sign in' }], learned: {}, group: [] })
  expect([goalOf(journal), doingOf(journal), movesOf(journal, true)]).toEqual([goalOf(PLAN), doingOf(PLAN), movesOf(PLAN, true)])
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
