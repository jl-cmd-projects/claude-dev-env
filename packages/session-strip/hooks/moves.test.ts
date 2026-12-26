import { expect, test } from 'claude-code/testing'

import type { ActionKind, Journal } from '../types'
import { record } from './journal.ts'
import type { JournalEvent } from './journal.ts'
import { movesOf, needsMoves, stepMarksOf } from './moves.ts'
import { isUnclearAsk, requestWords, shortRequest, wantedSentence } from './plain.ts'
import { EMPTY_JOURNAL } from './steps.ts'
import { doingOf, goalOf } from './view.ts'

const ACTS = ['Understand the request', 'Make the change', 'Check it works']

const run = (events: readonly JournalEvent[], from: Journal = EMPTY_JOURNAL): Journal => events.reduce(record, from)
const LONGEST_GOAL = 200
const asked = (said: string, isCommand = false): JournalEvent => {
  const words = requestWords(said, isCommand)
  return { kind: 'prompted', goal: wantedSentence(words, LONGEST_GOAL), request: words, isCommand }
}
const planned = (...items: [string, string][]): JournalEvent => ({ kind: 'planned', items: items.map(([title, status]) => ({ title, status })), isTodoList: false })
const acted = (shape: ActionKind, id: string): JournalEvent => ({ kind: 'actionStarted', id, shape, label: shape === 'run' ? 'Run the tests' : 'Read login.ts', place: 'Code', attempt: id })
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
  expect(movesOf(journal, true).at(-1)?.steps.at(-1)?.title).toBe('Tell the team')
  expect(labels(run([planned(['Build it', 'completed'], ['Test it', 'in_progress'])]))).toEqual(['Build it', 'Test it'])
  expect(labels(run([planned(['Rebuild slow checkout parts', 'in_progress'])]))).toEqual(['Rebuild slow checkout'])
  expect(labels(run([planned(['Fix the form', 'in_progress'], ['Fix the form', 'pending'], ['Fix the form', 'pending'])]))).toEqual(['Fix form', 'Next part', 'Last part'])
})

test('a plan names no file, and work done outside its steps names no move', () => {
  const files = run([planned(['src/login.ts', 'in_progress'], ['src/page.ts and more', 'pending'], ['Fix a.ts', 'pending'])])
  expect(labels(files)).toEqual(['First part', 'Next part', 'Last part'])
  expect(labels(run([planned(['Edit src/form.ts', 'in_progress'])]))).toEqual(['The whole job'])
  const early = run([planned(['Plan the page', 'completed'], ['Build the page', 'pending'], ['Test the page', 'pending']), acted('look', 'a')])
  expect(labels(early)).toEqual(['Plan page', 'Build page', 'Test page'])
  expect(marks(early)).toEqual(['done', 'now', 'planned'])
})

test('a move whose current step names a file takes its name from another plan step, never from work outside the plan', () => {
  const nameOf = (other: string): string[] => {
    const journal = run([planned(['Fix a.ts', 'pending'], [other, 'pending']), acted('look', 'a')])
    const steps = journal.steps.map(step => (step.origin === 'plan' ? step : { ...step, title: 'Look around' }))
    return labels({ ...journal, steps, moves: [{ label: 'a.ts', stepIds: steps.map(step => step.id) }] })
  }
  expect(nameOf('Write the tests')).toEqual(['Write tests'])
  expect(nameOf('Fix b.ts')).toEqual(['The whole job'])
})

test('a finished step of an old plan never names the move under way in the new plan', () => {
  const journal = run([planned(['Read signup code', 'in_progress']), acted('look', 'a'), planned(['Fix a.ts', 'in_progress'], ['Fix b.ts', 'pending'], ['Draw new page', 'pending'])])
  expect(labels(journal)).toEqual(['First part', 'Next part', 'Draw new page'])
  const [old, ...current] = journal.steps.map(step => step.id)
  expect(labels({ ...journal, moves: [{ label: 'a.ts', stepIds: [old ?? ''] }, { label: 'Draw page', stepIds: current }] })).toEqual(['Read signup code', 'Draw page'])
})

test('a command, a file, a count or a chat message never names a move or the goal', () => {
  const unsaid = [
    'Run make test', 'Run terraform apply', 'Run "npm test"', 'Run “npm test” twice', 'Run go test ./...', 'Run gh pr create', 'Run docker-compose up', 'Run Git push', 'Run rm -rf build',
    'Edit Makefile', 'Update Dockerfile', 'README', '42', '#42', '3 of 5 done', '12 tests pass', 'Two tests fail', 'No errors found', 'Yes, go ahead', 'Waiting for you', 'Let me check the logs', 'Thanks for waiting', 'Continue where you left off',
  ]
  for (const said of unsaid) {
    const named = [{ label: said, stepIds: [] }, { label: 'Fix form', stepIds: [] }, { label: 'Test form', stepIds: [] }]
    expect([said, ...labels(run([planned([said, 'in_progress'])]))]).toEqual([said, 'The whole job'])
    expect(labels({ ...EMPTY_JOURNAL, moves: named })).toEqual(ACTS)
    expect(goalOf({ ...run([asked('Fix the signup form now')]), adds: said })).toBe('Fix the signup form now')
  }
  expect(labels(run([planned(['Tests: 3 of 5', 'in_progress'])]))).toEqual(['Tests'])
  expect(labels(run([planned(['Run security checks', 'in_progress'])]))).toEqual(['Run security checks'])
  const named = { 'Fix 3 failing tests': 'Fix failing tests', 'Fix the last 20 commits': 'Fix last commits', 'Fix 2 bugs and 3 typos': 'Fix bugs', 'Fix the 3 failing tests': 'Fix failing tests', 'Read the 2 notes on pricing': 'Read notes', 'Spot check 10 rows': 'Spot check rows', 'Load test 4 servers': 'Load test servers', 'Then fix 3 tests': 'Then fix tests', 'Close 412': 'Close 412', 'Fix all 12 broken pages': 'Fix all broken', 'Run all 42 tests': 'Run all tests', 'Fix 12 of 40 links': 'The whole job', 'Close 5 of the 7 tickets': 'The whole job', 'Fix 3 of the failing tests': 'Fix failing tests', 'Task 1: Read signup code': 'Read signup code', 'Fix login - urgent': 'Fix login', 'Move to Python 3 now': 'Move to Python', 'Fix page not loading on phones': 'Fix page', 'Verify nothing is broken': 'The whole job', 'Remove all but the last entry': 'The whole job' }
  for (const [title, name] of Object.entries(named)) expect([title, ...labels(run([planned([title, 'in_progress'])]))]).toEqual([title, name])
  expect(goalOf(run([asked('Run a sale on the pricing page')]))).toBe('Run a sale on the pricing page')
  expect(['Build me a pricing page', 'Write us the landing page'].map(said => goalOf(run([asked(said)])))).toEqual(['Build a pricing page', 'Write the landing page'])
})

test('a check that something works keeps its name', () => {
  for (const title of ['Verify tests pass', 'Check login works', 'Make tests pass', 'Make login work']) expect(labels(run([planned([title, 'in_progress'])]))).toEqual([title])
  for (const said of ['Make sure the login page works on mobile', 'Make sure users can log in', 'Verify the login form works', 'Continue working on the pricing page']) expect(goalOf(run([asked(said)]))).toBe(said)
})

test('a cut never leaves a name that says nothing', () => {
  for (const title of ['Set up Next.js project', 'Set up docker', 'Clean up package.json', 'Take a look at src/auth.ts', 'Check if it works', 'Find out why login failed']) expect([title, ...labels(run([planned([title, 'in_progress'])]))]).toEqual([title, 'The whole job'])
  expect(labels(run([planned(['Fix the page that is broken', 'in_progress'])]))).toEqual(['Fix page'])
})

test('a noun with news about it never becomes the goal', () => {
  for (const news of ['Build takes forever now', 'Profile page crashes on load', 'Search returns nothing at all', 'Deploy took too long', 'Query takes ten seconds', 'Review came back clean'])
    expect([news, goalOf(run([asked(news)]))]).toEqual([news, ''])
  for (const said of ['Update the dependencies to latest versions', 'Build the signup pages for shops']) expect(goalOf(run([asked(said)]))).toBe(said)
})

test('a message that only says to carry on keeps the goal, and small talk never becomes one', () => {
  const nudges = [
    'Continue with your plan', 'Try one more time', 'Continue the previous task', 'Keep going with your work', 'Continue from where we were', 'Continue with step 2 of the plan',
    'Continue as planned', 'Continue with that then', 'Pick it back up', 'Proceed with the next step please',
  ]
  for (const nudge of nudges) expect([nudge, goalOf(run([asked('Fix the signup form now'), asked(nudge)]))]).toEqual([nudge, 'Fix the signup form now'])
  for (const chat of ['Keep me posted please', 'See my last message', 'Take a short break', 'Check back in ten minutes', 'Update me when done', 'Review complete, no findings', 'Fix confirmed on staging', 'Build log attached below', 'Close enough for me', 'Close but not quite', 'Clean work, thanks', 'Plan B then', 'Stop asking me questions', 'Use your judgment here', 'Look what you did', 'Drop that idea please']) expect([chat, goalOf(run([asked(chat)]))]).toEqual([chat, ''])
  for (const said of ['Fix the confirmed bugs in checkout', 'Look at the login page', 'Plan a launch party', 'Stop the banner flickering', 'Complete the signup form']) expect(goalOf(run([asked(said)]))).toBe(said)
  expect(goalOf(run([asked('Fix the signup form now'), asked('Try again on the pricing page')]))).not.toBe('Fix the signup form now')
})

test('the step under way is marked before an earlier one left open, and a half-done move is not done', () => {
  const skipped = run([planned(['Plan the page', 'pending'], ['Build the page', 'in_progress'], ['Test the page', 'pending'])])
  expect(marks(skipped)).toEqual(['planned', 'now', 'planned'])
  const half = run([planned(['Plan the page', 'completed'], ['Build the page', 'completed'], ['Test the page', 'pending'], ['Share the page', 'pending'])])
  expect(marks(half, false)).toEqual(['done', 'planned', 'planned'])
})

test('a step deleted from the plan is not shown', () => {
  expect(labels(run([planned(['Build the page', 'in_progress'], ['Old idea', 'deleted'], ['Test the page', 'pending'])]))).toEqual(['Build page', 'Test page'])
})

test('moves the small model names hold the steps it gave them, and a step it left out joins the move before', () => {
  const journal = run([planned(['Look', 'completed'], ['Build', 'in_progress'], ['Extra', 'pending'], ['Ship', 'pending'])])
  const [first = '', second = '', third = '', last = ''] = journal.steps.map(step => step.id)
  const labelled = { ...journal, moves: [{ label: 'Find slow parts', stepIds: [first] }, { label: 'Rebuild page.ts', stepIds: [second] }, { label: 'Share it', stepIds: [last] }] }
  expect(labels(labelled)).toEqual(['Find slow parts', 'Build', 'Share it'])
  expect(movesOf(labelled, true).map(move => move.steps.map(step => step.id))).toEqual([[first], [second, third], [last]])
  expect([needsMoves(journal), needsMoves(labelled)]).toEqual([true, true])
  expect(needsMoves({ ...journal, moves: [{ label: 'All of it', stepIds: [first, second, third, last] }] })).toBe(false)
  const gone = { label: 'Old idea', stepIds: ['gone'] }
  expect(labels({ ...labelled, moves: [...labelled.moves, gone] })).toEqual(['Find slow parts', 'Build', 'Share it'])
  expect(labels({ ...journal, moves: [gone] })).toEqual(labels(journal))
})

test('names are asked for once, and work outside the plan does not ask again', () => {
  const start = run([asked('Fix the signup form')])
  expect([needsMoves(start), needsMoves({ ...start, moves: [{ label: 'Find bug', stepIds: [] }] })]).toEqual([true, false])
  const early = run([planned(['Build the page', 'pending']), acted('look', 'a')])
  const planIds = early.steps.filter(step => step.origin === 'plan').map(step => step.id)
  expect(needsMoves({ ...early, moves: [{ label: 'Build it', stepIds: planIds }] })).toBe(false)
})

test('work done before the plan joins its first move, and the last move stays current until the turn ends', () => {
  const plan = planned(['Measure speed', 'in_progress'], ['Rebuild form', 'pending'], ['Publish page', 'pending'])
  expect(labels(run([acted('look', 'a'), plan]))).toEqual(['Measure speed', 'Rebuild form', 'Publish page'])
  const finished = run([planned(['Measure speed', 'completed'], ['Rebuild form', 'completed'], ['Publish page', 'completed'])])
  expect([marks(finished), marks(finished, false)]).toEqual([['done', 'done', 'now'], ['done', 'done', 'done']])
  const five = run([planned(...['Measure speed', 'Rebuild form', 'Publish page', 'Tell people', 'Watch errors'].map((title): [string, 'pending'] => [title, 'pending']))])
  const moves = five.steps.map(step => ({ label: step.title, stepIds: [step.id] }))
  expect(movesOf({ ...five, moves }, true).map(move => move.steps.length)).toEqual([1, 1, 3])
  expect(labels({ ...run([asked('Fix the signup form')]), moves: moves.slice(0, 3) })).toEqual(ACTS)
  expect(movesOf(run([acted('look', 'a')], finished), true).map(move => move.steps.length)).toEqual([1, 1, 2])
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
  expect(marks(checked, false)).toEqual(['done', 'done', 'planned'])
  expect(movesOf(checked, true).map(move => move.steps.map(step => step.actions.map(action => action.id)))).toEqual([[['a', 'b']], [['c', 'd']], [['e']]])
  expect(movesOf(checked, true).map(stepMarksOf)).toEqual([['done'], ['done'], ['now']])
  expect(movesOf(start, true).map(stepMarksOf)).toEqual([['now'], ['planned'], ['planned']])
  expect(marks(run([acted('change', 'f')], checked))).toEqual(['done', 'now', 'planned'])
  expect(marks(run([acted('change', 'a')], start))).toEqual(['planned', 'now', 'planned'])
})

test('with no plan each move holds only its own steps, named by their most common work, and a new turn or request starts clean', () => {
  const start = run([asked('Fix the signup form'), acted('look', 'a')])
  const nextTurn = run([{ kind: 'turnEnded', isAnswered: true, isStopped: false, question: '' }, { kind: 'turnStarted' }], start)
  expect(movesOf(nextTurn, true).map(stepMarksOf)).toEqual([['now'], ['planned'], ['planned']])
  const changed = run([acted('change', 'b'), acted('change', 'c'), acted('look', 'd')], nextTurn)
  expect(movesOf(changed, true).map(move => move.steps.map(step => step.title))).toEqual([['Reading'], ['Making changes'], []])
  expect(marks(run([asked('Rebuild the page footer today')], changed))).toEqual(['now', 'planned', 'planned'])
})

test('names from the small model replace the three actions only when they share no word and name no file', () => {
  const withNames = (...names: string[]): string[] => labels({ ...run([asked('Fix the signup form')]), moves: names.map(label => ({ label, stepIds: [] })) })
  expect(withNames('Find the bug', 'Fix the form', 'Try on phone')).toEqual(['Find bug', 'Fix form', 'Try on phone'])
  expect(withNames('Read signup form', 'Fix signup form', 'Test signup form')).toEqual(ACTS)
  expect(withNames('Read the forms', 'Fix the form', 'Try it out')).toEqual(ACTS)
  expect(withNames('Fix login page', 'Fix signup form', 'Fix home screen')).toEqual(ACTS)
  expect(withNames('Fix it', 'Fix it', 'Fix it')).toEqual(ACTS)
  expect(withNames('Find bug', 'Fix form', 'Try on phone', 'Ship page')).toEqual(ACTS)
  expect(withNames('Read a.ts', 'Fix the form', 'Try on phone')).toEqual(ACTS)
  expect(withNames('Fix the form')).toEqual(ACTS)
})

const GOALS: Record<string, string> = {
  'Fix the signup form': 'Fix the signup form',
  'Can you make the whole checkout page load much faster for people on phones?': 'make the whole checkout page load much faster for people on phones',
  'Fix the login page, it is broken': 'Fix the login page',
  'Add red, green and blue buttons': 'Add red, green and blue buttons',
  'Find what is slow on the home page': 'Find what is slow on the home page',
  'Retry the failed tests': 'Retry the failed tests',
  'Now fix the signup form. It fails on phones.': 'fix the signup form',
  'Rebuild the login code in src/login.ts': 'Rebuild the login code',
  'Rebuild login in the src/login.ts file': 'Rebuild login',
  'Fix the signup form\nIt fails on phones': 'Fix the signup form',
  'Fix the signup form - it fails on phones': 'Fix the signup form',
  'Rebuild red login buttons near page top left corner': 'Rebuild red login buttons near page top left',
  'Fix login.ts so the test passes': '',
  'Rename Mr. Smith to Dr. Jones': 'Rename Mr. Smith to Dr. Jones',
  'Add support for GitHub sign in': 'Add support for GitHub sign in',
  'Fix the iPhone layout': 'Fix the iPhone layout',
  'Rebuild login in GitHub/form': 'Rebuild login',
  'Ok, can you fix login speed': 'fix login speed',
  'Hey, fix the login page': 'fix the login page',
  'Also fix the footer': 'fix the footer',
  'Also, fix login speed': 'fix login speed',
  'Lets add dark mode': 'add dark mode',
  'Just fix the signup form': 'fix the signup form',
  "Let's add dark mode": 'add dark mode',
  'I\u2019d like to add dark mode': 'add dark mode',
  'Fix the page and check it works': 'Fix the page and check it works',
  'Fix the login on GitHub. Thanks': 'Fix the login on GitHub',
  'Build login page': '',
  'Fix café.ts': '',
  'Run npm test and fix what fails': '',
  'Update the docs for `make build` users': 'Update the docs',
  'Set up Docker for the shop': 'Set up Docker for the shop',
  'Fix GitHub.ts': '',
  'Fix GitHub-form.ts': '',
  'Edit .env values': '',
  'Fix the page I made': 'Fix the page I made',
  'Fix broken links on main': '',
  'Merge pending pull requests': '',
  'Continue the move to the new host': 'Continue the move to the new host',
  'Fix the button broken on phones': 'Fix the button broken on phones',
  'Close stuck support tickets': '',
  'Fix images missing on phones': '',
  'Merge completed branches': '',
  'Please build an error page': 'build an error page',
  'Can you fix broken links on main': 'fix broken links on main',
  'Search for cheap flights': 'Search for cheap flights',
  'Remove unused pages from the shop': 'Remove unused pages from the shop',
  'Push errors to the log': '',
  'Close the tickets stuck in review': 'Close the tickets stuck in review',
}

for (const [said, goal] of Object.entries(GOALS)) {
  test(`an instruction becomes the goal: ${said}`, () => {
    expect(goalOf(run([asked(said)]))).toBe(goal)
  })
}

const CHAT = [
  'Add button missing on phones',
  'Also build takes forever now',
  'Also deploy took too long',
  'Just close but not quite',
  'Just plan B for now thanks',
  'Install takes forever now',
  'Sort returns wrong results',
  'Center column overlaps the menu on phones',
  'Install finished fine',
  'Restart fixed it',
  'Handle that later',
  'Undo that last change',
  'Explain yourself',
  'Increase in errors this week',
  'Deploy succeeded on staging',
  'Fix deployed to staging',
  'Build successful on main',
  'Pull request approved by Anna',
  'Test flaky on windows',
  'Download link expired',
  'Search page blank on phones',
  'Sync stopped working yesterday',
  'Fix landed this morning',
  'Keep that in mind',
  'Save it for later',
  'Continue when you are ready',
  'Continue once the tests pass',
  'Continue where you left off',
  'Continue from where you left off.',
  'Keep going until you are done',
  'Keep going until form.ts compiles',
  'Continue with the rest',
  'Continue with the remaining steps',
  'Finish the remaining steps',
  'Continue with step two',
  'Continue with the next one',
  'Finish the rest of the plan',
  'Finish what you started',
  'Try again with more detail',
  'Plan approved, go ahead',
  'Copy that, thanks',
  'Build broken on main',
  'Build still failing on main',
  'Deploy green on main',
  'Push rejected on main',
  'Merge blocked by review',
  'Fix already merged',
  'Draft ready for your review',
  'Search still slow on phones',
  'Close button broken on phones',
  'Build just failed on main',
  'Merge just went through on main',
  'Fix still not working on phones',
  'Close button not working on phones',
  'Build passing on main',
  'Build completed successfully',
  'Link broken on the home page',
  'Pick up where you left off',
  'View broken on phones',
  'Deploy still running on staging',
  'Finish up what you were doing',
  'i am seeing a weird mod ui now',
  'I am waiting on the map to be saved today',
  'Build is broken again now',
  'Build isn\u2019t passing on main',
  'Next test run on phones',
  'Build failed again on main today',
  'Test fails on my phone',
  'First run failed on the lock file',
  'Look, I am tired of this',
  'look i am tired of this',
  'Merge conflicts are everywhere in here',
  'plan looks good to me',
  'can you see this?',
  'Test the page they failed',
  'look i feel this page',
  'Plan sounds good to me',
  'Deploy finished on main today',
  'Merge conflict on main',
  "let's see what happens",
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
  expect(goalAfter('/Fix the signup form')).toBe('fix the signup form')
  expect(goalAfter('/careful-mode fix login')).toBe('fix login')
  expect(goalAfter('/fix signup form')).toBe('fix signup form')
  expect(goalAfter('/compact')).toBe('')
  expect(doingOf(run([asked('/compact', true)], before))).toBe('Working on your request')
})

test('the gain the small model names comes first, unless it is a status sentence or names a file', () => {
  const journal = run([asked('Fix the signup form')])
  expect(goalOf({ ...journal, adds: 'A signup form for phones' })).toBe('Signup form for phones')
  expect(goalOf({ ...journal, adds: 'Red login buttons load twice fast everywhere' })).toBe('Red login buttons load twice fast')
  expect(goalOf({ ...journal, request: 'try again' })).toBe('Fix the signup form')
  for (const adds of ['', 'I am waiting', "I'm done", 'I\u2019m done', "It's done", 'Tests pass now', 'Reading the login code', 'Still working on it', 'The form is broken', 'src/form.ts']) expect(goalOf({ ...journal, adds })).toBe('Fix the signup form')
})

test('what it is doing comes from the small model, else the current step, else the request, and never names a file', () => {
  const start = run([asked('Fix the signup form')])
  expect(doingOf(start)).toBe('Fixing signup form')
  const working = run([planned(['Me: rebuild the form in src/form.ts', 'in_progress'], ['Tests for phones', 'pending'])], start)
  expect(doingOf(working)).toBe('Rebuilding form')
  expect(doingOf({ ...working, doing: 'Making the form shorter' })).toBe('Making form shorter')
  expect(doingOf({ ...working, doing: 'Me: making big red login buttons load faster' })).toBe('Making big red login buttons load faster')
  expect(doingOf(run([asked('Add a page where users can log in')]))).toBe('Adding page where users can log in')
  expect(doingOf({ ...working, doing: 'src/form.ts' })).toBe('Rebuilding form')
  const titled = (title: string): string => doingOf(run([planned([title, 'in_progress'])], start))
  expect(titled('Step 2: Fix the form')).toBe('Fixing form')
  expect(titled('1. Fix the form')).toBe('Fixing form')
  expect(titled('Step 4')).toBe('Fixing signup form')
  const after = (first: string, second: string): string => doingOf(run([planned(['Rebuild the form', first], ['Tests for phones', second])], working))
  expect(after('completed', 'pending')).toBe('Fixing signup form')
  expect(after('completed', 'in_progress')).toBe('Tests for phones')
  expect(after('completed', 'completed')).toBe('Finishing up')
})

const names = (list: readonly string[], ids: readonly string[]) => ids.map((id, index) => ({ label: list[index] ?? '', stepIds: [id] }))

function renamed(first: readonly string[], then: JournalEvent[]): Journal {
  const journal = run([planned(...first.map((title): [string, string] => [title, 'pending']))])
  return run(then, { ...journal, moves: names(['Learn signup', 'Repair signup', 'Try signup'], journal.steps.map(step => step.id)) })
}

const SIGNUP = ['Read signup code', 'Fix signup form', 'Test signup form']

test('names for a plan are kept while its steps are, and dropped with the steps they named', () => {
  expect(labels(renamed(SIGNUP, []))).toEqual(['Learn signup', 'Repair signup', 'Try signup'])
  const swapped = renamed(SIGNUP, [planned(['Draw price page', 'pending'], ['Build price page', 'pending'], ['Share price page', 'pending'])])
  expect(labels(swapped)).toEqual(['Draw price page', 'Build price page', 'Share price page'])
  expect(needsMoves(swapped)).toBe(true)
})

test('work left from an earlier plan does not name the new one', () => {
  const longer = renamed(SIGNUP, [planned(['Read signup code', 'in_progress'], ['Fix signup form', 'pending'], ['Test signup form', 'pending']), { kind: 'actionStarted', id: 'a', shape: 'look', label: 'Read it', place: '', attempt: '' }, planned(['Draw new page', 'pending'], ['Build new page', 'pending'], ['Share new page', 'pending'], ['Tell people', 'pending'])])
  expect(labels(longer).length).toBe(3)
  expect(labels(longer)).not.toContain('Learn signup')
})

test('a place in the plan is left out of a move name', () => {
  expect(labels(run([planned(['Step 1 of 3: read signup code', 'pending'], ['Phase 2: fix signup form', 'pending'], ['3. Test signup form', 'pending'])]))).toEqual(['Read signup code', 'Fix signup form', 'Test signup form'])
})

test('a nudge to carry on keeps the goal', () => {
  const journal = run([asked('Fix the signup form now'), asked('Continue where you left off')])
  expect(goalOf(journal)).toBe('Fix the signup form now')
})

for (const said of ['Copy that, now build the pricing page', 'Try again on the pricing page', 'Keep going, and add a pricing page', 'Carry on with the pricing page', 'Keep going until the tests pass, build the pricing page', 'Continue until it works. Add a dark mode switch', 'Continue until the tests pass then build the pricing page', 'Try again until it works and rename the footer', 'Keep going until done also add a pricing page'])
  test(`a new request after a nudge starts over: ${said}`, () => {
    expect(run([asked('Fix the signup form now'), planned(['Fix signup form', 'completed']), asked(said)]).ask).toBe(2)
  })

for (const said of ['Add dark mode', 'Fix the footer', 'Create a page'])
  test(`a short new request starts over: ${said}`, () => {
    const journal = run([asked('Fix the signup form now'), planned(['Read signup code', 'completed'], ['Fix signup form', 'completed']), asked(said)])
    expect(goalOf(journal)).toBe(said)
    expect(labels(journal)).toEqual(ACTS)
  })

for (const [said, goal] of [['Keep going until the tests pass, then build the pricing page', 'build the pricing page'], ['Continue until it works. Add dark mode', 'Add dark mode'], ['Continue and add dark mode', 'add dark mode'], ['Copy that, now build the pricing page', 'build the pricing page']] as const)
  test(`the goal after a nudge is the new request: ${said}`, () => {
    expect(goalOf(run([asked('Fix the signup form now'), asked(said)]))).toBe(goal)
  })

test('a command in a step never shows', () => {
  const journal = run([planned(['Fix signup form', 'completed'], ['Run npm test', 'in_progress'], ['Run `make ship`', 'pending'])])
  expect(labels(journal)).toEqual(['Fix signup form', 'Next part', 'Last part'])
  expect(doingOf(journal)).toBe('Working on your request')
})

test('a gain that is only a report or a nudge gives way to the request', () => {
  for (const adds of ['Build broken on main', 'Plan approved, go ahead', 'Ready for review']) expect(goalOf({ ...run([asked('Fix the signup form')]), adds })).toBe('Fix the signup form')
})

test('a plan that keeps one old step drops the names of the steps that left', () => {
  const lastKept = renamed(SIGNUP, [planned(['Draw price page', 'in_progress'], ['Build price page', 'pending'], ['Test signup form', 'pending'], ['Tell people', 'pending'])])
  const firstKept = renamed(SIGNUP, [planned(['Read signup code', 'completed'], ['Draw price page', 'in_progress'], ['Share price page', 'pending'])])
  for (const journal of [lastKept, firstKept]) {
    expect(labels(journal)).toHaveLength(3)
    expect(labels(journal).filter(label => ['Learn signup', 'Repair signup', 'Try signup'].includes(label))).toEqual([])
  }
})

test('a deleted task takes its name with it, and a step added later keeps the names there', () => {
  const journal = renamed(SIGNUP, [])
  const longer = record(journal, planned(...SIGNUP.map((title): [string, string] => [title, 'pending']), ['Tell people', 'pending']))
  expect(labels(longer)).toEqual(['Learn signup', 'Repair signup', 'Try signup'])
  const tasks = run([{ kind: 'taskAdded', id: '1', title: 'Read code' }, { kind: 'taskAdded', id: '2', title: 'Fix form' }])
  const named = { ...tasks, moves: names(['Learn it', 'Repair it'], ['task:1', 'task:2']) }
  const reused = run([{ kind: 'taskChanged', id: '1', title: '', status: 'deleted' }, { kind: 'taskAdded', id: '1', title: 'Draw price page' }], named)
  expect(labels(reused)).not.toContain('Learn it')
  expect(needsMoves(reused)).toBe(true)
})

test('a move that loses one of its steps loses its name too', () => {
  const PLAN = ['Fix signup form', 'Run the tests', 'Commit the change', 'Open pull request']
  const shared = (journal: Journal): Journal => ({ ...journal, moves: [{ label: 'Repair signup', stepIds: journal.steps.slice(0, 2).map(step => step.id) }, { label: 'Share it', stepIds: journal.steps.slice(2).map(step => step.id) }] })
  const replan = (...titles: string[]): JournalEvent => planned(...titles.map((title): [string, string] => [title, 'pending']))
  const plan = shared(run([replan(...PLAN)]))
  const tasks = shared(run(PLAN.map((title, index): JournalEvent => ({ kind: 'taskAdded', id: String(index + 1), title }))))
  expect(labels(plan)).toEqual(['Repair signup', 'Share it'])
  for (const journal of [
    record(plan, replan('Draw price page', 'Build price page', ...PLAN.slice(1))),
    record(plan, replan(...PLAN.slice(1))),
    record(tasks, { kind: 'taskChanged', id: '1', title: 'Draw price page', status: '' }),
    record(tasks, { kind: 'taskChanged', id: '1', title: '', status: 'deleted' }),
  ]) {
    expect(labels(journal)).not.toContain('Repair signup')
    expect(needsMoves(journal)).toBe(true)
  }
  expect(labels(record(tasks, { kind: 'taskChanged', id: '1', title: '', status: 'completed' }))).toEqual(['Repair signup', 'Share it'])
})

test('two moves given one name do not both show it', () => {
  const journal = renamed(SIGNUP, [])
  const twice = { ...journal, moves: journal.moves.map(move => ({ ...move, label: 'Repair signup' })) }
  expect(labels(twice)).toEqual(['Repair signup', 'Fix signup form', 'Test signup form'])
})

test('a one-step plan worked on and then replaced leaves no name behind', () => {
  const journal = renamed(['Read signup code'], [planned(['Read signup code', 'in_progress']), acted('look', 'a'), planned(['Draw price page', 'in_progress'], ['Build price page', 'pending'])])
  expect(labels(journal)).toEqual(['Draw price page', 'Build price page'])
})

test('a short new request drops the old goal, and a short nudge keeps it', () => {
  const before = run([asked('Fix the signup form now'), planned(['Fix signup form', 'completed'])])
  for (const said of ['Fix login bug', 'Update dependencies', 'Build pricing page', 'Run the tests', 'Fix bugs', 'Looks good. Fix login bug.', 'Deploy to staging', 'Export to CSV', 'Why is the login page this slow?', 'Continue where you left off. Also the footer is broken.']) {
    const after = run([asked(said)], before)
    expect([said, goalOf(after), after.ask - before.ask]).toEqual([said, '', 1])
  }
  for (const said of ['Take a look', 'Look into it', 'Dig into it', 'Skip this step', 'Get this done', 'Implement the fix', 'Implement option 2', 'Finish the implementation', 'Implement both', 'Implement those changes', 'Begin implementation', 'Pick one', 'Find out why', 'Rebase and push', 'Push to main', 'Expand on that', 'Get to work', 'Build failed', 'Check again', 'Ship it', 'Ship now', 'Commit and push', 'Try harder', 'Retry the last step', 'Complete the remaining work', 'Sounds good', 'Merge', 'Fix pushed', 'Merge conflict', 'Test failure', 'Keep testing', 'Keep trying', 'Keep both', 'Stop guessing', 'Pick option 2', 'Follow the plan', 'Verify first', 'Take care', 'Good. Continue tomorrow morning.', 'Get started', 'Implement the plan', 'Execute the plan.', 'Try something else', 'Try another way', 'Dig deeper', 'Look closer', 'Explain why', 'Explain more', 'Check your work', 'Commit the changes', 'Push changes', 'Continue the refactor']) {
    const after = run([asked(said)], before)
    expect([said, goalOf(after), after.ask - before.ask]).toEqual([said, 'Fix the signup form now', 0])
  }
})

test('a request that names something new after a when starts over', () => {
  const before = run([asked('Fix the signup form now')])
  for (const said of ['Start as soon as you can on the pricing page', 'Continue after lunch with the pricing page', 'Try after lunch to fix the login page', 'Continue after this with billing page work', 'Start when ready - build the pricing page', 'Try once more to fix the footer', 'Redo as soon as possible the footer on the home page']) {
    expect([said, run([asked(said)], before).ask - before.ask]).toEqual([said, 1])
  }
})

test('a number that names something stays in the name of its step', () => {
  const titles = ['Phase 1 rollout plan', 'Wait 30 seconds', 'Fix error 404 page', 'Offer 30 day trial', 'Draft chapter 2 intro', 'Fix the 404 page', 'Create a 404 page']
  expect(titles.flatMap(title => labels(run([planned([title, 'in_progress'])])))).toEqual(['Phase 1 rollout', 'Wait 30 seconds', 'Fix error 404', 'Offer 30 day', 'Draft chapter 2', 'Fix 404 page', 'Create 404 page'])
})

test('a short message in the middle of a plan is part of it, and a longer one starts over', () => {
  const during = run([asked('Fix the signup form now'), planned(['Read signup code', 'completed'], ['Fix signup form', 'in_progress'])])
  for (const said of ['Check the logs', 'Find the bug', 'Push the branch', 'Open a PR', 'Read the docs', 'Add dark mode']) {
    const after = run([asked(said)], during)
    expect([said, goalOf(after), after.ask - during.ask]).toEqual([said, 'Fix the signup form now', 0])
  }
  for (const said of ['Add dark mode. The toggle should sit in the header.', 'Add a login page']) expect(run([asked(said)], during).ask - during.ask).toBe(1)
})

test('the goal is the sentence that asks for work, wherever it stands in the message', () => {
  const before = run([asked('Fix the signup form now')])
  const cases: [string, string][] = [
    ['Continue until it works. Add dark mode', 'Add dark mode'],
    ['Add dark mode. Keep going until the tests pass.', 'Add dark mode'],
    ['Fix the footer. Try again if it fails.', 'Fix the footer'],
    ['Fix the footer. The links overlap on phones.', 'Fix the footer'],
    ['The page is slow on phones. Make the images smaller.', 'Make the images smaller'],
    ['Migrate to Postgres', 'Migrate to Postgres'],
    ['Run the tests. Add dark mode', 'Add dark mode'],
    ['Shrink the logo', 'Shrink the logo'],
    ['Search for flights', 'Search for flights'],
    ['Create a 30 day trial', 'Create a 30 day trial'],
    ['Can you fix the footer? The links overlap.', 'fix the footer'],
    ['Why am I seeing this error?\n\nCheck the network connection and try again.', ''],
    ['What do you think of this plan?\n1. Add a login page\n2. Add a pricing page', ''],
    ['How does the login work? Keep your answer short.', ''],
    ['Can you help? Add a login page to my shop.', 'Add a login page to my shop'],
    ['Hi! How are you? Please add a login page to my shop.', 'add a login page to my shop'],
    ['Commit the changes. Then add a login page to the shop.', 'add a login page to the shop'],
    ['Make a plan. Then add a login page to the shop.', 'add a login page to the shop'],
    ['The pricing page needs a yearly plan option. Make the changes.', ''],
    ['The checkout page crashes when I press pay. Explain why.', ''],
    ['My shop needs a login page. Use Google sign in. Keep the styles.', ''],
    ['Login page is broken on phones. Check the console. Fix the layout.', ''],
    ['Make the changes. Add dark mode', 'Add dark mode'],
    ['Check the logs. Then fix the crash in checkout.', 'fix the crash in checkout'],
    ['Restart the server. Then fix the crash in checkout.', 'fix the crash in checkout'],
    ['Add dark mode. The toggle should sit in the header.', 'Add dark mode'],
    ['Did it work? Please open a pull request for the login page.', 'open a pull request for the login page'],
    ['All done? Now add a login page to my shop.', 'add a login page to my shop'],
  ]
  for (const [said, goal] of cases) expect([said, goalOf(run([asked(said)], before))]).toEqual([said, goal])
})

test('the steps of a finished plan never name the moves of the next request', () => {
  const next = run([asked('Fix the signup form now'), planned(['Read signup code', 'completed'], ['Fix signup form', 'completed']), asked('Build the pricing page')])
  expect(next.steps.length).toBe(2)
  expect([labels(next), marks(next), doingOf(next), needsMoves(next)]).toEqual([ACTS, ['now', 'planned', 'planned'], 'Building pricing page', true])
  const added = run([{ kind: 'taskChanged', id: '9', title: 'Draw the prices', status: 'in_progress' }], next)
  expect([labels(added), doingOf(added)]).toEqual([['Draw prices'], 'Drawing prices'])
  expect(movesOf(added, true).flatMap(move => move.steps.map(step => step.title))).toEqual(['Draw the prices'])
  const reopened = run([{ kind: 'moved', isAdvance: false, done: [], start: 2 }], next)
  expect(labels(reopened)).toEqual(['Fix signup form'])
  expect(labels(run([{ kind: 'moved', isAdvance: true, done: [], start: 0 }], reopened))).toEqual(['Fix signup form'])
  const done: [string, string][] = [['Read signup code', 'completed'], ['Fix signup form', 'completed']]
  expect(labels(run([planned(...done, ['Draw the prices', 'in_progress'])], next))).toEqual(['Draw prices'])
  expect(doingOf(run([planned(...done)], next))).toBe('Building pricing page')
  expect(labels(run([planned(['Draw the prices', 'completed'], ['Fix signup form', 'in_progress'])], next))).toEqual(['Draw prices', 'Fix signup form'])
  const tasks: Journal = { ...next, steps: next.steps.map((step, index) => ({ ...step, id: `task:${index}` })) }
  const again = run([{ kind: 'taskChanged', id: '1', title: '', status: 'pending' }, { kind: 'taskChanged', id: '1', title: '', status: 'completed' }], tasks)
  expect([labels(again), doingOf(again)]).toEqual([['Fix signup form'], 'Finishing up'])
})

test('a request that was cut short ends with the mark that says so', () => {
  const said = `Remove the accounts from the customer list on the old website ${'that belong to people who left '.repeat(4)}but keep the staff ones`
  const line = doingOf(run([{ kind: 'prompted', request: said, goal: `${said.slice(0, 129)}…`, isCommand: false }]))
  expect(line.startsWith('Removing accounts')).toBe(true)
  expect(line.endsWith('…')).toBe(true)
})

test('a second sentence that limits a request drops the goal instead of showing only the first sentence', () => {
  for (const said of ["Delete all the test users. Don't touch the admin account.", 'Delete the old invoices. Keep the ones from 2024.']) {
    const words = requestWords(said, false)
    const goal = wantedSentence(words, LONGEST_GOAL)
    expect(isUnclearAsk(words, goal)).toBe(true)
    expect(shortRequest(words, 8)).toBe('')
    expect(goalOf(run([{ kind: 'prompted', goal, request: words, isCommand: false, isUnclear: isUnclearAsk(words, goal) }]))).toBe('')
  }
  const kept = 'Remove all the old users but keep the admins.'
  const words = requestWords(kept, false)
  const goal = wantedSentence(words, LONGEST_GOAL)
  expect(isUnclearAsk(words, goal)).toBe(false)
  expect(goalOf(run([{ kind: 'prompted', goal, request: words, isCommand: false, isUnclear: isUnclearAsk(words, goal) }]))).toBe('Remove all the old users but keep the admins')
})

test('conditional step shortening falls back and spelled-out one is stripped', () => {
  const conditional = run([asked('Fix the signup form on phones.'), planned(['Fix the login button if api.test.ts passes', 'in_progress'])])
  expect(doingOf(conditional)).toBe('Fixing signup form on phones')
  const oneBug = run([asked('Fix the signup form on phones.'), planned(['Fix one bug', 'in_progress'])])
  expect(doingOf(oneBug)).toBe('Fixing bug')
})

test('a carried paused task resumed on a follow-up turn keeps the active move mark', () => {
  const journal = run([
    asked('Ship the checkout page.'),
    { kind: 'tasksFound', tasks: [{ id: '2', title: 'Check the checkout page', status: 'in_progress' }, { id: '1', title: 'Build the checkout page', status: 'in_progress' }] },
    asked('Now finish the rest of the checkout page.'),
    { kind: 'taskChanged', id: '2', title: 'Check the checkout page', status: 'pending', isHelper: false },
  ])
  const nowMoves = movesOf(journal, true).filter(move => move.mark === 'now')
  expect(nowMoves).toHaveLength(1)
  expect(nowMoves[0]?.steps.some(step => step.id === 'task:1')).toBe(true)
  expect(movesOf(journal, false).filter(move => move.mark === 'now')).toHaveLength(0)
})

test('a carried active task keeps the active move mark even when a new task arrives after an interjection', () => {
  const activeCarried = run([
    { kind: 'tasksFound', tasks: [{ id: '1', title: 'Build checkout', status: 'in_progress' }] },
    { kind: 'interjected', request: 'Switch focus', goal: 'Switch focus' },
    { kind: 'tasksFound', tasks: [{ id: '1', title: 'Build checkout', status: 'in_progress' }, { id: '2', title: 'Test checkout', status: 'in_progress' }] },
  ])
  const activeNow = movesOf(activeCarried, true).filter(move => move.mark === 'now')
  expect(activeNow).toHaveLength(1)
  expect(activeNow[0]?.steps.some(step => step.id === 'task:1')).toBe(true)

  const pausedCarried = run([
    { kind: 'tasksFound', tasks: [{ id: '1', title: 'Build checkout', status: 'in_progress' }] },
    { kind: 'interjected', request: 'Switch focus', goal: 'Switch focus' },
    { kind: 'taskChanged', id: '2', title: 'Test checkout', status: 'in_progress', isHelper: false },
    { kind: 'taskChanged', id: '2', title: 'Test checkout', status: 'pending', isHelper: false },
  ])
  const pausedNow = movesOf(pausedCarried, true).filter(move => move.mark === 'now')
  expect(pausedNow).toHaveLength(1)
  expect(pausedNow[0]?.steps.some(step => step.id === 'task:1')).toBe(true)
})
