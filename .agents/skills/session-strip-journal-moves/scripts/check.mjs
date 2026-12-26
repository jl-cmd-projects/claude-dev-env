import { dirname, join, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { parseArgs } from 'node:util'

const here = dirname(fileURLToPath(import.meta.url))
const { values } = parseArgs({ options: { hooks: { type: 'string' }, maxDepth: { type: 'string' } } })
const hooksDir = resolve(values.hooks ?? join(here, '../../../../packages/session-strip/hooks'))
const MAX_JOURNAL_DEPTH = Number(values.maxDepth ?? 4)
const MAX_DRILL_STATES = 20_000
const ACTIONS_KEPT = 400

const { record } = await import(pathToFileURL(join(hooksDir, 'journal.ts')).href)
const { isPlanned, movesOf, stepMarksOf } = await import(pathToFileURL(join(hooksDir, 'moves.ts')).href)
const {
  CLOSED,
  anchorAt,
  foldRun,
  isOpen,
  pageSize,
  pressAction,
  pressClose,
  pressMove,
  pressNeeds,
  pressPart,
  pressRun,
  pressStep,
  pressStuck,
  showMore,
  showOlder,
  shownOf,
} = await import(pathToFileURL(join(hooksDir, 'drill.ts')).href)
const { EMPTY_JOURNAL, isHelpRunning, isInHand, isSetAside } = await import(pathToFileURL(join(hooksDir, 'steps.ts')).href)
const { doingOf, planOf } = await import(pathToFileURL(join(hooksDir, 'view.ts')).href)

const PROPERTIES = [
  'SingleActiveMove',
  'OneInProgressStep',
  'ActiveInProgressStepMarked',
  'ActivePausedStepInHandMarked',
  'DrillWellFormed',
  'DrillCloseAndToggle',
  'ActionCapAndHelperRetention',
]

const noteViolation = (map, property, path, detail) => {
  if (!map.has(property)) map.set(property, { path, detail })
}

const PLAN_EVENTS = [
  { label: 'planned([A in_progress])', event: { kind: 'planned', items: [{ title: 'A', status: 'in_progress' }], isTodoList: false } },
  { label: 'planned([A in_progress, B pending])', event: { kind: 'planned', items: [{ title: 'A', status: 'in_progress' }, { title: 'B', status: 'pending' }], isTodoList: false } },
  { label: 'planned([A completed, B in_progress])', event: { kind: 'planned', items: [{ title: 'A', status: 'completed' }, { title: 'B', status: 'in_progress' }], isTodoList: false } },
]

const STATIC_EVENTS = [
  { label: 'tasksFound([1:A in_progress])', event: { kind: 'tasksFound', tasks: [{ id: '1', title: 'A', status: 'in_progress' }] } },
  { label: 'tasksFound([1:A in_progress, 2:B in_progress])', event: { kind: 'tasksFound', tasks: [{ id: '1', title: 'A', status: 'in_progress' }, { id: '2', title: 'B', status: 'in_progress' }] } },
  { label: 'tasksFound([1:A pending, 2:B in_progress])', event: { kind: 'tasksFound', tasks: [{ id: '1', title: 'A', status: 'pending' }, { id: '2', title: 'B', status: 'in_progress' }] } },
  ...[['1', 'A'], ['2', 'B']].flatMap(([id, title]) => [
    ...['pending', 'in_progress', 'completed', 'deleted'].map(status => ({
      label: `taskChanged(${id}:${title} -> ${status})`,
      event: { kind: 'taskChanged', id, title, status, isHelper: false },
    })),
    { label: `taskChanged(${id}:${title} -> in_progress, helper)`, event: { kind: 'taskChanged', id, title, status: 'in_progress', isHelper: true } },
  ]),
  { label: 'interjected("Switch focus")', event: { kind: 'interjected', goal: 'Switch focus' } },
  { label: 'answered', event: { kind: 'answered' } },
  { label: 'turnStarted', event: { kind: 'turnStarted' } },
  { label: 'turnEnded(finished)', event: { kind: 'turnEnded', isAnswered: true, isStopped: false, question: '' } },
  { label: 'turnEnded(stopped)', event: { kind: 'turnEnded', isAnswered: false, isStopped: true, question: '' } },
]

const MOVE_EVENTS = [
  { label: 'moved(advance)', event: { kind: 'moved', isAdvance: true, done: [], start: 0 } },
  { label: 'moved(start=2)', event: { kind: 'moved', isAdvance: false, done: [1], start: 2 } },
]

const ACTION_START_EVENTS = [
  { label: 'actionStarted(a1, look)', event: { kind: 'actionStarted', id: 'a1', shape: 'look', label: 'Read a.ts', place: 'a.ts', attempt: 'a1' } },
  { label: 'actionStarted(a2, change)', event: { kind: 'actionStarted', id: 'a2', shape: 'change', label: 'Edit a.ts', place: 'a.ts', attempt: 'a2' } },
]

const PROMPT_EVENT = { label: 'prompted("Build it")', event: { kind: 'prompted', goal: 'Build it', request: 'Build it', isCommand: false } }
const ACTION_END_EVENT = { label: 'actionEnded(a1, passed)', event: { kind: 'actionEnded', id: 'a1', shape: 'look', outcome: 'passed', helperId: '' } }

function journalEventsFor(journal) {
  const events = [...STATIC_EVENTS]
  if (journal.serial <= 2) events.push(...PLAN_EVENTS)
  if (journal.steps.some(step => step.id.startsWith('plan:'))) events.push(...MOVE_EVENTS)
  if (journal.ask < 2) events.push(PROMPT_EVENT)
  if (journal.actions.length < 2 && journal.serial <= 3) events.push(...ACTION_START_EVENTS)
  if (journal.actions.some(action => action.id === 'a1' && action.outcome === 'running')) events.push(ACTION_END_EVENT)
  if (journal.steps.some(step => step.id.startsWith('task:')) && journal.moves.length === 0) {
    events.push({
      label: 'labelled(moves: Build/Check)',
      event: {
        kind: 'labelled',
        ask: journal.ask,
        batch: [],
        learnedStepId: '',
        adds: '',
        moves: [{ label: 'Build', stepIds: ['task:1'] }, { label: 'Check', stepIds: ['task:2'] }],
        shortSteps: [],
        askedInStepId: journal.currentStepId,
        doing: '',
        title: '',
        isNewStep: false,
        learned: '',
      },
    })
  }
  return events
}

const journalKey = journal =>
  JSON.stringify([
    journal.ask,
    journal.ending,
    journal.currentStepId,
    journal.asked,
    journal.doing,
    journal.moves.map(move => [move.label, move.stepIds]),
    journal.steps.map(step => [
      step.id,
      step.title,
      step.status,
      step.origin,
      Boolean(step.isFromBefore),
      Boolean(step.isFromLastAsk),
      Boolean(step.isInterrupted),
      step.aside ?? '',
    ]),
    journal.actions.map(action => [action.id, action.stepId, action.kind, action.outcome]),
  ])

function checkJournalInvariants(journal, violations, path) {
  const inProgress = journal.steps.filter(step => step.status === 'in_progress')
  const stepIds = journal.steps.map(step => step.id)
  if (inProgress.length > 1) noteViolation(violations, 'OneInProgressStep', path, `${inProgress.length} steps are in_progress: ${inProgress.map(step => step.id).join(', ')}`)
  if (new Set(stepIds).size !== stepIds.length) noteViolation(violations, 'OneInProgressStep', path, `duplicate step ids: ${stepIds.join(', ')}`)

  const workingMoves = movesOf(journal, true)
  const idleMoves = movesOf(journal, false)
  const workingNow = workingMoves.filter(move => move.mark === 'now')
  const idleNow = idleMoves.filter(move => move.mark === 'now')

  if (workingNow.length > 1) noteViolation(violations, 'SingleActiveMove', path, `working mode marked ${workingNow.length} moves as now`)
  if (idleNow.length > 0 || idleMoves.some(move => stepMarksOf(move).includes('now'))) noteViolation(violations, 'SingleActiveMove', path, `idle mode marked ${idleNow.length} move(s) as now`)
  if (workingMoves.length < 1 || workingMoves.length > 3) noteViolation(violations, 'SingleActiveMove', path, `working mode returned ${workingMoves.length} moves (expected 1..3)`)
  if (new Set(workingMoves.map(move => move.id)).size !== workingMoves.length) noteViolation(violations, 'SingleActiveMove', path, 'duplicate move ids in workingMoves')
  for (const move of workingMoves) {
    if (move.label.trim() === '') noteViolation(violations, 'SingleActiveMove', path, `move ${move.id} has blank label`)
    if (stepMarksOf(move).length !== Math.max(1, move.steps.length)) noteViolation(violations, 'SingleActiveMove', path, `move ${move.id} stepMarksOf length mismatch`)
  }
  if (doingOf(journal).trim() === '') noteViolation(violations, 'SingleActiveMove', path, 'doingOf(journal) returned blank words')

  if (isPlanned(journal)) {
    const visiblePlan = planOf(journal)
    const hasOld = journal.steps.some(step => step.isFromLastAsk)
    const fresh = visiblePlan.filter(step => !step.isFromLastAsk)
    const mayLeadIds = new Set((hasOld && fresh.length > 0 ? fresh : visiblePlan).map(step => step.id))
    const activeInHand = journal.steps.find(step => mayLeadIds.has(step.id) && !isSetAside(step) && isInHand(journal, step))
    if (activeInHand && (workingNow.length !== 1 || !workingNow[0].steps.some(step => step.id === activeInHand.id))) {
      const property = activeInHand.status === 'paused' ? 'ActivePausedStepInHandMarked' : 'ActiveInProgressStepMarked'
      noteViolation(
        violations,
        property,
        path,
        `step ${activeInHand.id} (status=${activeInHand.status}, isFromLastAsk=${Boolean(activeInHand.isFromLastAsk)}, currentStepId=${journal.currentStepId}) is active in hand and eligible to lead, but workingMoves marked [${workingNow.map(move => move.id).join(', ')}]`,
      )
    }
  }
}

function exploreJournalMoves() {
  const violations = new Map()
  const visited = new Set([journalKey(EMPTY_JOURNAL)])
  const queue = [{ journal: EMPTY_JOURNAL, path: [] }]
  let transitions = 0

  checkJournalInvariants(EMPTY_JOURNAL, violations, [])

  for (let head = 0; head < queue.length; head += 1) {
    const { journal, path } = queue[head]
    if (path.length >= MAX_JOURNAL_DEPTH) continue
    for (const { label, event } of journalEventsFor(journal)) {
      transitions += 1
      const next = record(journal, event)
      const nextKey = journalKey(next)
      if (!visited.has(nextKey)) {
        visited.add(nextKey)
        const nextPath = [...path, label]
        checkJournalInvariants(next, violations, nextPath)
        queue.push({ journal: next, path: nextPath })
      }
    }
  }

  return { states: visited.size, transitions, maxDepth: MAX_JOURNAL_DEPTH, violations }
}

const SAMPLE_STEPS = Array.from({ length: 10 }, (_, index) => ({
  id: `s${index + 1}`,
  title: `Step ${index + 1}`,
  status: index === 3 ? 'in_progress' : index < 3 ? 'completed' : 'pending',
  learned: '',
  actions: [],
}))

const CLOSED_KEY = JSON.stringify(CLOSED)

function drillEventsFor(drill) {
  const events = [
    { label: 'pressClose()', fn: () => pressClose(), check: nextKey => (nextKey === CLOSED_KEY ? '' : 'pressClose did not return CLOSED') },
    {
      label: 'pressNeeds()',
      fn: pressNeeds,
      check: (nextKey, next) => (drill.isAskOpen ? (nextKey === CLOSED_KEY ? '' : 'second pressNeeds did not close') : next.isAskOpen === true && next.moveId === '' ? '' : 'pressNeeds did not open cleanly'),
    },
  ]

  for (const moveId of ['0', '1']) {
    for (const isPlan of [false, true]) {
      events.push(
        {
          label: `pressMove(${moveId}, ${isPlan})`,
          fn: pressMove(moveId, isPlan),
          check: (nextKey, next) =>
            isOpen(drill, moveId, isPlan)
              ? nextKey === CLOSED_KEY ? '' : `second pressMove(${moveId}, ${isPlan}) did not close`
              : next.moveId === moveId && next.isPlan === isPlan && !next.isAskOpen ? '' : `pressMove(${moveId}, ${isPlan}) produced malformed drill`,
        },
        {
          label: `pressStuck(${moveId}, a1, ${isPlan})`,
          fn: pressStuck(moveId, 'a1', isPlan),
          check: (nextKey, next) =>
            isOpen(drill, moveId, isPlan) && drill.actionId === 'a1'
              ? nextKey === CLOSED_KEY ? '' : `second pressStuck(${moveId}, a1, ${isPlan}) did not close`
              : next.moveId === moveId && next.actionId === 'a1' && next.isPlan === isPlan && !next.isAskOpen ? '' : 'pressStuck produced malformed drill',
        },
      )
    }
  }

  if (drill.moveId !== '') {
    for (const stepId of ['s1', 's2']) {
      events.push({
        label: `pressStep(${stepId})`,
        fn: pressStep(stepId),
        check: (_, next) => (next.stepId === (drill.stepId === stepId ? '' : stepId) && next.partId === '' ? '' : `pressStep(${stepId}) failed toggle or partId reset`),
      })
    }
    events.push(
      { label: 'pressPart(p1)', fn: pressPart('p1'), check: (_, next) => (next.partId === (drill.partId === 'p1' ? '' : 'p1') ? '' : 'pressPart(p1) failed toggle') },
      { label: 'pressRun(r1)', fn: pressRun('r1'), check: (_, next) => (next.runId === 'r1' ? '' : 'pressRun did not set runId') },
      { label: 'foldRun([a1])', fn: foldRun(['a1']), check: (_, next) => (next.runId === '' && next.actionId === (drill.actionId === 'a1' ? '' : drill.actionId) ? '' : 'foldRun did not clear runId/held actionId') },
      { label: 'pressAction(a1)', fn: pressAction('a1'), check: (_, next) => (next.actionId === (drill.actionId === 'a1' ? '' : 'a1') ? '' : 'pressAction failed toggle') },
      { label: 'anchorAt(start, 0)', fn: anchorAt('start', 0), check: (_, next) => (next.anchor?.edge === 'start' && next.anchor?.index === 0 ? '' : 'anchorAt(start, 0) failed') },
      { label: 'anchorAt(end, 5)', fn: anchorAt('end', 5), check: (_, next) => (next.anchor?.edge === 'end' && next.anchor?.index === 5 ? '' : 'anchorAt(end, 5) failed') },
    )
    if (drill.pages < 3) events.push({ label: 'showMore()', fn: showMore, check: (_, next) => (next.pages === drill.pages + 1 && next.anchor === undefined ? '' : 'showMore failed pages increment or anchor clear') })
    if (drill.dotPages < 2) events.push({ label: 'showOlder()', fn: showOlder, check: (_, next) => (next.dotPages === drill.dotPages + 1 ? '' : 'showOlder failed dotPages increment') })
  }

  return events
}

function checkDrillState(drill, violations, path) {
  if ([drill.moveId, drill.stepId, drill.partId, drill.runId, drill.actionId].some(field => typeof field !== 'string')) {
    noteViolation(violations, 'DrillWellFormed', path, 'non-string field on drill state')
  }
  if (drill.pages < 1 || drill.dotPages < 1) noteViolation(violations, 'DrillWellFormed', path, `invalid page counts pages=${drill.pages} dotPages=${drill.dotPages}`)
  if (drill.isAskOpen && drill.moveId !== '') noteViolation(violations, 'DrillWellFormed', path, `isAskOpen and moveId=${drill.moveId} are open together`)
  const shown = shownOf(SAMPLE_STEPS, drill.pages, pageSize(drill.pages), drill.anchor)
  if (shown.from < 0 || shown.from > SAMPLE_STEPS.length || shown.steps.length > pageSize(drill.pages)) {
    noteViolation(violations, 'DrillWellFormed', path, `shownOf slice out of bounds: from=${shown.from} len=${shown.steps.length}`)
  }
  if (shown.hasEarlier !== (shown.from > 0) || shown.hasLater !== (shown.from + shown.steps.length < SAMPLE_STEPS.length)) {
    noteViolation(violations, 'DrillWellFormed', path, 'shownOf hasEarlier/hasLater flags disagree with slice bounds')
  }
  if (shown.steps.some(step => step.title.trim() === '')) noteViolation(violations, 'DrillWellFormed', path, 'shownOf produced a step with blank words')
}

function exploreDrill() {
  const violations = new Map()
  const visited = new Set([CLOSED_KEY])
  const queue = [{ drill: CLOSED, path: [] }]
  let transitions = 0
  let isTruncated = false

  checkDrillState(CLOSED, violations, [])

  for (let head = 0; head < queue.length; head += 1) {
    const { drill, path } = queue[head]
    for (const { label, fn, check } of drillEventsFor(drill)) {
      transitions += 1
      const next = fn(drill)
      const nextKey = JSON.stringify(next)
      const toggleIssue = check(nextKey, next)
      if (toggleIssue) noteViolation(violations, 'DrillCloseAndToggle', [...path, label], toggleIssue)
      if (!visited.has(nextKey)) {
        if (visited.size >= MAX_DRILL_STATES) {
          isTruncated = true
          continue
        }
        visited.add(nextKey)
        const nextPath = [...path, label]
        checkDrillState(next, violations, nextPath)
        queue.push({ drill: next, path: nextPath })
      }
    }
  }

  return { states: visited.size, transitions, isTruncated, violations }
}

function verifyActionCapAndHelpers() {
  const violations = new Map()
  let scenarios = 0

  for (const runningCount of [0, 1, 2, 3]) {
    for (const finishedCount of [0, 1, 2]) {
      for (const extraActions of [400, 405]) {
        for (const endOutcome of ['passed', 'failed', 'stopped']) {
          scenarios += 1
          let journal = EMPTY_JOURNAL
          const runningIds = []
          const finishedIds = []

          for (let i = 0; i < runningCount; i += 1) {
            runningIds.push(`hRun${i}`)
            journal = record(journal, { kind: 'actionStarted', id: `runH${i}`, shape: 'helper', label: `Helper ${i}`, place: '', attempt: '' })
            journal = record(journal, { kind: 'helperStarted', helperId: `hRun${i}`, callId: `runH${i}`, parentId: '', name: `worker-${i}` })
          }
          for (let i = 0; i < finishedCount; i += 1) {
            finishedIds.push(`finH${i}`)
            journal = record(journal, { kind: 'actionStarted', id: `finH${i}`, shape: 'helper', label: `Done ${i}`, place: '', attempt: '' })
            journal = record(journal, { kind: 'helperStarted', helperId: `hFin${i}`, callId: `finH${i}`, parentId: '', name: `done-${i}` })
            journal = record(journal, { kind: 'helperEnded', helperId: `hFin${i}`, outcome: endOutcome })
          }
          for (let i = 0; i < extraActions; i += 1) {
            journal = record(journal, { kind: 'actionStarted', id: `plain${i}`, shape: 'look', label: 'Read x.ts', place: 'x.ts', attempt: '' })
          }

          const expectedLen = ACTIONS_KEPT + runningCount
          const allRunningKept = runningIds.every(id => journal.actions.some(action => action.helpers.some(helper => helper.id === id && helper.isRunning)))
          const allFinishedEvicted = finishedIds.every(id => !journal.actions.some(action => action.id === id))
          if (journal.actions.length !== expectedLen || !allRunningKept || !allFinishedEvicted) {
            noteViolation(violations, 'ActionCapAndHelperRetention', [`running=${runningCount}`, `finished=${finishedCount}`, `extra=${extraActions}`, `end=${endOutcome}`], `len=${journal.actions.length} (expected ${expectedLen}), allRunningKept=${allRunningKept}, allFinishedEvicted=${allFinishedEvicted}`)
          }

          for (const helperId of runningIds) journal = record(journal, { kind: 'helperEnded', helperId, outcome: endOutcome })
          journal = record(journal, { kind: 'actionStarted', id: 'afterEnd', shape: 'look', label: 'Read y.ts', place: 'y.ts', attempt: '' })
          if (journal.actions.length !== ACTIONS_KEPT || journal.actions.some(isHelpRunning)) {
            noteViolation(violations, 'ActionCapAndHelperRetention', [`running=${runningCount}`, `finished=${finishedCount}`, `extra=${extraActions}`, `after helperEnded(${endOutcome}) + plain action`], `after closing helpers: len=${journal.actions.length} (expected ${ACTIONS_KEPT})`)
          }
        }
      }
    }
  }

  return { scenarios, violations }
}

const startedAt = performance.now()
const journalResult = exploreJournalMoves()
const drillResult = exploreDrill()
const capResult = verifyActionCapAndHelpers()
const elapsedMs = Math.round(performance.now() - startedAt)
const allViolations = new Map([...journalResult.violations, ...drillResult.violations, ...capResult.violations])

console.log(`Hooks directory: ${hooksDir}`)
console.log(`Journal+Moves BFS (depth <= ${journalResult.maxDepth}): ${journalResult.states} unique states, ${journalResult.transitions} transitions (exhaustive to depth ${journalResult.maxDepth})`)
console.log(`Drill BFS: ${drillResult.states} unique states, ${drillResult.transitions} transitions${drillResult.isTruncated ? ' (TRUNCATED at cap)' : ' (exhaustive)'}`)
console.log(`ActionCap+Helpers grid: ${capResult.scenarios} scenarios (exhaustive)`)
console.log(`Elapsed: ${elapsedMs} ms\n`)

for (const property of PROPERTIES) {
  const violation = allViolations.get(property)
  if (!violation) {
    console.log(`PASS  ${property}`)
  } else {
    console.log(`FAIL  ${property}`)
    console.log(`  Counterexample (${violation.path.length} step${violation.path.length === 1 ? '' : 's'}):`)
    violation.path.forEach((step, index) => console.log(`    ${index + 1}. ${step}`))
    console.log(`  Detail: ${violation.detail}`)
  }
}

if (drillResult.isTruncated) {
  console.error('\nDrill state space hit cap before exhaustion.')
  process.exit(2)
}

process.exit(allViolations.size === 0 ? 0 : 1)
