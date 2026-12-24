import { expect, test } from 'claude-code/testing'

import type { ActionKind, Journal } from '../types'
import { record } from './journal.ts'
import type { JournalEvent } from './journal.ts'
import { movesOf, needsMoves, stepMarksOf } from './moves.ts'
import { requestWords } from './plain.ts'
import { EMPTY_JOURNAL } from './steps.ts'
import { doingOf, goalOf } from './view.ts'

const FILE_NAME = /\w\.\w|\//
const ACTS = ['Understand the request', 'Make the change', 'Check it works']

const run = (events: readonly JournalEvent[], from: Journal = EMPTY_JOURNAL): Journal => events.reduce(record, from)
const asked = (said: string, isCommand = false): JournalEvent => {
  const words = requestWords(said, isCommand)
  return { kind: 'prompted', goal: words, request: words, isCommand }
}
const planned = (...items: [string, string][]): JournalEvent => ({ kind: 'planned', items: items.map(([title, status]) => ({ title, status })) })
const acted = (shape: ActionKind, id: string): JournalEvent => ({ kind: 'actionStarted', id, shape, label: 'Read login.ts', place: 'Code', attempt: id })
const labels = (journal: Journal): string[] => movesOf(journal, true).map(move => move.label)
const marks = (journal: Journal, isWorking = true): string[] => movesOf(journal, isWorking).map(move => move.mark)

test('with a plan each move is named from its step titles, and the one holding the current step is marked', () => {
  const journal = run([
    asked('Make the checkout page load faster'),
    planned(
      ['Measure how slow the page is', 'completed'],
      ['Pick the simplest plan', 'completed'],
      ['Rebuild the slow parts of src/page.ts', 'in_progress'],
      ['Write the tests', 'pending'],
      ['Publish the page', 'pending'],
      ['Me: tell the team', 'pending'],
    ),
  ])
  expect(labels(journal)).toEqual(['Pick simplest plan', 'Rebuild slow parts', 'Publish page'])
  expect(marks(journal)).toEqual(['done', 'now', 'planned'])
  expect(marks(journal, false)).toEqual(['done', 'planned', 'planned'])
  expect(movesOf(journal, true).map(stepMarksOf)).toEqual([['done', 'done'], ['now', 'planned'], ['planned', 'planned']])
  expect(labels(run([planned(['Build it', 'completed'], ['Test it', 'in_progress'])]))).toEqual(['Build it', 'Test it'])
})

test('a plan names no file, and work done outside its steps names no move', () => {
  const files = run([planned(['src/login.ts', 'in_progress'], ['src/page.ts and more', 'pending'], ['Fix a.ts', 'pending'])])
  expect(labels(files).join(' ')).not.toMatch(FILE_NAME)
  const early = run([planned(['Plan the page', 'completed'], ['Build the page', 'pending'], ['Test the page', 'pending']), acted('look', 'a')])
  expect(labels(early)).toEqual(['Plan page', 'Build page', 'Test page'])
  expect(marks(early)).toEqual(['done', 'now', 'planned'])
})

test('moves the small model names hold the steps it gave them, and a step it left out joins the move before', () => {
  const journal = run([planned(['Look', 'completed'], ['Build', 'in_progress'], ['Extra', 'pending'], ['Ship', 'pending'])])
  const [first = '', second = '', third = '', last = ''] = journal.steps.map(step => step.id)
  const labelled = { ...journal, moves: [{ label: 'Find slow parts', stepIds: [first] }, { label: 'Rebuild page.ts', stepIds: [second] }, { label: 'Share it', stepIds: [last] }] }
  expect(labels(labelled)).toEqual(['Find slow parts', 'Build', 'Share it'])
  expect(movesOf(labelled, true).map(move => move.steps.map(step => step.id))).toEqual([[first], [second, third], [last]])
  expect([needsMoves(journal), needsMoves(labelled)]).toEqual([true, true])
  expect(needsMoves({ ...journal, moves: [{ label: 'All of it', stepIds: [first, second, third, last] }] })).toBe(false)
})

test('with no plan the moves are three different actions that follow the work', () => {
  const start = run([asked('Fix the signup form in src/form.ts')])
  expect(labels(start)).toEqual(ACTS)
  expect(marks(start)).toEqual(['now', 'planned', 'planned'])
  const looked = run([acted('run', 'a'), acted('look', 'b')], start)
  expect(marks(looked)).toEqual(['now', 'planned', 'planned'])
  const changed = run([acted('change', 'c'), acted('look', 'd')], looked)
  expect(marks(changed)).toEqual(['done', 'now', 'planned'])
  const checked = run([acted('run', 'e')], changed)
  expect(marks(checked)).toEqual(['done', 'done', 'now'])
  expect(marks(checked, false)).toEqual(['done', 'done', 'done'])
  expect(movesOf(checked, true).map(move => move.steps.map(step => step.actions.map(action => action.id)))).toEqual([[['a', 'b']], [['c', 'd']], [['e']]])
})

test('names from the small model replace the three actions only when all three differ and name no file', () => {
  const withNames = (...names: string[]): string[] => labels({ ...run([asked('Fix the signup form')]), moves: names.map(label => ({ label, stepIds: [] })) })
  expect(withNames('Find the bug', 'Fix the form', 'Try the form')).toEqual(['Find bug', 'Fix form', 'Try form'])
  expect(withNames('Fix it', 'Fix it', 'Fix it')).toEqual(ACTS)
  expect(withNames('Read a.ts', 'Fix the form', 'Try the form')).toEqual(ACTS)
  expect(withNames('Fix the form')).toEqual(ACTS)
})

const GOALS: Record<string, string> = {
  'Fix the signup form': 'Fix the signup form',
  'Can you make the whole checkout page load much faster for people on phones?': 'make the whole checkout page load much faster',
  'Fix the login page, it is broken': 'Fix the login page',
  'Add red, green and blue buttons': 'Add red, green and blue buttons',
  'Find what is slow on the home page': 'Find what is slow on the home page',
  'Retry the failed tests': 'Retry the failed tests',
  'Now fix the signup form. It fails on phones.': 'fix the signup form',
  'Rebuild the login code in src/login.ts': 'Rebuild the login code',
  'Fix login.ts so the test passes': '',
}

for (const [said, goal] of Object.entries(GOALS)) {
  test(`an instruction becomes the goal: ${said}`, () => {
    expect(goalOf(run([asked(said)]))).toBe(goal)
  })
}

const CHAT = [
  'i am seeing a weird mod ui now',
  'I am waiting on the map to be saved today',
  'Build is broken again now',
  'Build failed again on main today',
  'Test fails on my phone',
  'First run failed on the lock file',
  'Look, I am tired of this',
  'look i am tired of this',
  'Merge conflicts are everywhere in here',
  'plan looks good to me',
  'can you see this?',
  'try again',
  'keep going please',
  'Update: still broken on phones',
  'Still blocked on the review',
  'What does the login page do?',
  'yes',
  '',
]

for (const said of CHAT) {
  test(`chat never becomes the goal or the doing line: ${said}`, () => {
    const journal = run([asked(said), acted('look', 'a')])
    expect(goalOf(journal)).toBe('')
    expect(doingOf(journal)).toBe('Working on your request')
    expect(labels(journal)).toEqual(ACTS)
  })
}

test('after a slash command the goal is the new request, and a verb in its name stays', () => {
  const before = run([asked('Make the login test pass today'), acted('look', 'a')])
  const goalAfter = (said: string): string => goalOf(run([asked(said, true)], before))
  expect(goalAfter('/fix the signup form')).toBe('fix the signup form')
  expect(goalAfter('/review the signup page for bugs')).toBe('review the signup page for bugs')
  expect(goalAfter('/careful-mode fix login')).toBe('fix login')
  expect(goalAfter('/compact')).toBe('')
  expect(doingOf(run([asked('/compact', true)], before))).toBe('Working on your request')
})

test('the gain the small model names comes first, unless it is a status sentence or names a file', () => {
  const journal = run([asked('Fix the signup form')])
  expect(goalOf({ ...journal, adds: 'A signup form for phones' })).toBe('Signup form for phones')
  for (const adds of ['', 'I am waiting', "I'm done", 'Still working on it', 'The form is broken', 'src/form.ts']) expect(goalOf({ ...journal, adds })).toBe('Fix the signup form')
})

test('what it is doing comes from the small model, else the current step, else the request, and never names a file', () => {
  const start = run([asked('Fix the signup form')])
  expect(doingOf(start)).toBe('Fixing signup form')
  const working = run([planned(['Me: rebuild the form in src/form.ts', 'in_progress'], ['Tests for phones', 'pending'])], start)
  expect(doingOf(working)).toBe('Rebuilding form')
  expect(doingOf({ ...working, doing: 'Making the form shorter' })).toBe('Making form shorter')
  expect(doingOf({ ...working, doing: 'src/form.ts' })).toBe('Rebuilding form')
  const after = (first: string, second: string): string => doingOf(run([planned(['Rebuild the form', first], ['Tests for phones', second])], working))
  expect(after('completed', 'pending')).toBe('Fixing signup form')
  expect(after('completed', 'in_progress')).toBe('Tests for phones')
  expect(after('completed', 'completed')).toBe('Finishing up')
})
