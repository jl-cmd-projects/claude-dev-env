const HOVER_MAX_CELLS = 64
const OUTCOME_LABELS = { running: 'Running', passed: 'Passed', failed: 'Failed', stopped: 'Stopped' }
const OUTCOME_WORDS = { running: 'running', passed: '', failed: 'failed', stopped: 'stopped' }
const OUTCOME_GLYPHS = { running: '▶', passed: '✓', failed: '✕', stopped: '⊘' }
const MARK_GLYPHS = { done: '✓', now: '▶', planned: '○' }
const STANDING_ORDER = {
  needs: 0,
  stuck: 1,
  working: 2,
  waiting: 3,
  left: 4,
  stopped: 5,
  checking: 6,
  unknown: 7,
  done: 8,
  none: 9,
}

const countLabel = (count, noun) => `${count} ${noun}${count === 1 ? '' : 's'}`
const outcomeOfAll = actions => (actions.some(action => action.outcome === 'running') ? 'running' : (actions.at(-1)?.outcome ?? 'passed'))
const withOutcome = (words, outcome) => [words, OUTCOME_WORDS[outcome]].filter(Boolean).join(' ')

function cleanHoverLines(core, lines) {
  return lines
    .map(line => core.text.clipCells(core.redact.redact(line).replace(/\s+/g, ' ').trim(), HOVER_MAX_CELLS))
    .filter(Boolean)
}

function learnedNote(core, step, moveLabel = '') {
  const learned = core.plain.plainOnly(step.learned)
  if (!learned || core.plain.samePhrase(learned, step.title) || (moveLabel !== '' && core.plain.samePhrase(learned, moveLabel))) return ''
  return `Learned: ${learned}`
}

function moveSummary(core, move, marks) {
  let done = 0
  let active = 0
  let planned = 0
  let failedAction
  let activeStep
  let learned = ''
  for (let i = 0; i < move.steps.length; i += 1) {
    const step = move.steps[i]
    const mark = marks[i]
    if (mark === 'done') done += 1
    else if (mark === 'now') active += 1
    else if (mark === 'planned') planned += 1
    if (move.mark === 'now' && mark === 'now' && (step.id === move.currentId || !activeStep)) activeStep = step
    const note = learnedNote(core, step, move.label)
    if (note) learned = note
    for (let j = step.actions.length - 1; j >= 0; j -= 1) {
      if (step.actions[j].outcome === 'failed') {
        failedAction = step.actions[j]
        break
      }
    }
  }
  const counts = [done && `${done} done`, active && `${active} active`, planned && `${planned} planned`].filter(Boolean).join(', ') || 'No steps yet'
  const activeAction = activeStep?.actions.at(-1)
  const inWords = action => withOutcome(core.view.actionWords(action), action.outcome)
  const actionDetail = activeAction && !core.plain.samePhrase(inWords(activeAction), move.label) ? `Now: ${inWords(activeAction)}` : ''
  const detail = failedAction
    ? `Failed: ${core.view.actionWords(failedAction)}`
    : activeStep
      ? activeStep.title && !core.plain.samePhrase(activeStep.title, move.label)
        ? `Now: ${activeStep.title}`
        : actionDetail || learned
      : learned
  return cleanHoverLines(core, [counts, detail])
}

function stepSummary(core, step, { moveLabel = '', hasInlineLearned = false, litActionId = '' } = {}) {
  let failedCount = 0
  let latestFailed
  let running
  for (const action of step.actions) {
    if (action.outcome === 'failed') {
      failedCount += 1
      latestFailed = action
    } else if (action.outcome === 'running') running = action
  }
  const counts =
    step.actions.length === 0
      ? 'No actions yet'
      : failedCount > 0
        ? `${countLabel(step.actions.length, 'action')} (${failedCount} failed)`
        : countLabel(step.actions.length, 'action')
  const note = hasInlineLearned ? '' : learnedNote(core, step, moveLabel)
  const failedDetail = latestFailed && latestFailed.id !== litActionId ? `Failed: ${core.view.actionWords(latestFailed)}` : ''
  const runningDetail = running && running.id !== litActionId && !core.plain.samePhrase(core.view.actionWords(running), step.title) ? `Now: ${core.view.actionWords(running)}` : ''
  const detail = note || failedDetail || runningDetail
  return cleanHoverLines(core, [counts, detail])
}

function tileSummary(core, tile) {
  if (tile.kind === 'dot') {
    const outcome = OUTCOME_LABELS[tile.action.outcome]
    const status = tile.action.helperCalls > 0 ? `${outcome} (${countLabel(tile.action.helperCalls, 'helper call')})` : outcome
    return cleanHoverLines(core, [`${core.view.actionWords(tile.action)} · ${status}`])
  }
  let failedCount = 0
  for (const action of tile.held) if (action.outcome === 'failed') failedCount += 1
  const status = failedCount > 0 ? `${failedCount} failed` : OUTCOME_LABELS[outcomeOfAll(tile.held)].toLowerCase()
  const firstWords = core.view.actionWords(tile.first)
  const lastWords = core.view.actionWords(tile.held.at(-1))
  const span = firstWords === lastWords ? firstWords : `${firstWords} -> ${lastWords}`
  return cleanHoverLines(core, [`${countLabel(tile.held.length, 'action')} (${status})`, span])
}

function buildRibbon(core, step, drill) {
  const actions = step.actions
  if (actions.length === 0) return { tiles: [], hasEarlier: false }
  const isUnfolded = held => held.some(action => action.id === drill.runId || action.id === drill.actionId)
  const recent = core.ribbon.newest(actions, core.ribbon.DOTS_PER_PAGE * drill.dotPages, action => action.id === drill.actionId)
  const runs = core.ribbon.runsOf(actions).filter(held => held.some(action => recent.includes(action)))
  const focusOf = held => (drill.actionId === '' ? 'none' : held.some(action => action.id === drill.actionId) ? 'lit' : 'faded')
  const tiles = runs.flatMap(held => {
    const [first] = held
    if (!first) return []
    const makeDot = action => {
      const focus = focusOf([action])
      return {
        kind: 'dot',
        id: action.id,
        glyph: core.view.glyphOf(action),
        outcome: action.outcome,
        focus,
        hoverSummary: focus === 'lit' ? [] : tileSummary(core, { kind: 'dot', action }),
      }
    }
    if (held.length < core.ribbon.LONG_RUN) return held.map(makeDot)
    if (isUnfolded(held)) {
      return [
        ...held.map(makeDot),
        {
          kind: 'fold',
          id: first.id,
          heldIds: held.map(action => action.id),
          label: 'Fold',
        },
      ]
    }
    return [
      {
        kind: 'stack',
        id: first.id,
        lastActionId: held.at(-1).id,
        count: held.length,
        glyph: `${core.view.glyphOf(first)}…`,
        outcome: outcomeOfAll(held),
        focus: focusOf(held),
        hoverSummary: tileSummary(core, { kind: 'stack', first, held }),
      },
    ]
  })
  return { tiles, hasEarlier: runs[0]?.[0] !== actions[0] }
}

function buildStepDetail(core, step, drill, moveLabel) {
  const parts = core.ribbon.partsOf(step.actions)
  const open = parts.find(part => part.id === drill.partId && part.actions.length > 1)
  const size = core.drill.ROWS_PER_PAGE * drill.dotPages
  const shown = core.ribbon.newest(parts, size, part => part === open)
  const hasEarlierParts = shown.length < parts.length
  const shownKeys = new Set()
  const projectedParts = shown.map(part => {
    const outcome = outcomeOfAll(part.actions)
    const label = withOutcome(core.view.partWords(part.label, part.actions), outcome)
    shownKeys.add(`${OUTCOME_GLYPHS[outcome]} ${label}`)
    const isOpen = part === open
    const recentActions = isOpen ? core.ribbon.newest(part.actions, size, action => action.id === drill.actionId) : []
    const actions = recentActions.map(action => {
      const actionText = withOutcome(core.view.actionWords(action), action.outcome)
      shownKeys.add(`${OUTCOME_GLYPHS[action.outcome]} ${actionText}`)
      return {
        id: action.id,
        glyph: OUTCOME_GLYPHS[action.outcome],
        outcome: action.outcome,
        label: actionText,
        isLit: drill.actionId === action.id,
      }
    })
    return {
      id: part.id,
      singleActionId: part.actions.length === 1 ? part.actions[0].id : '',
      glyph: OUTCOME_GLYPHS[outcome],
      outcome,
      label,
      isOpen,
      hasEarlierActions: isOpen && recentActions.length < part.actions.length,
      actions,
    }
  })
  return {
    learned: learnedNote(core, step, moveLabel),
    empty: step.actions.length === 0,
    hasEarlierParts,
    parts: projectedParts,
    shownKeys,
  }
}

export function projectSession(core, record, { columns = 96, maxRows = 16 } = {}) {
  const state = core.strip.hiddenAgain(record.state)
  const journal = record.journal
  const drill = core.drill.drillFrom(record.drill)
  const isWorking = Boolean(record.isWorking)
  const stands = core.strip.standing(state, isWorking)
  const isDone = stands === 'done'
  const isArchivable = isDone && !record.archived
  const told = core.redact.redact(record.notice || '')
  const candidateDoing = stands === 'working' && core.view.isMidTurn(journal) ? core.view.doingOf(journal) : ''
  const rawDoing = candidateDoing === core.view.WORKING ? '' : candidateDoing

  const rawMoves = isDone ? core.moves.finishedMoves(journal) : core.moves.movesOf(journal, isWorking)
  const wantsMoves = core.view.hasWork(journal) && (core.view.isMidTurn(journal) || !isWorking)
  const isDoingRepeated = wantsMoves && rawDoing !== '' && rawMoves.some(move => move.mark === 'now' && core.plain.samePhrase(move.label, rawDoing))
  const doing = isDoingRepeated ? '' : rawDoing

  const rawGoal = core.view.goalOf(journal)
  const goal =
    !rawGoal || (doing !== '' && core.plain.samePhrase(rawGoal, doing)) || rawMoves.some(move => core.plain.samePhrase(move.label, rawGoal))
      ? ''
      : rawGoal

  const wholeAsk = stands === 'needs' && drill.isAskOpen ? core.redact.redact(journal.question || state.ask || state.waitingFor || '') : ''
  const lines = core.strip.view(state, isWorking, maxRows, { columns, isArchivable, told, doing, wholeAsk })
  const headlineLine = lines.find(line => line.tone === 'headline')?.text ?? core.strip.HEADLINES[stands]
  const askLine = lines.find(line => line.tone === 'ask')?.text ?? ''

  const failingAction = stands === 'stuck' ? core.journal.stuckOn(journal) : null
  let failing = null
  if (failingAction) {
    for (const move of rawMoves) {
      const stepIndex = move.steps.findIndex(step => step.actions.some(action => action.id === failingAction.id))
      if (stepIndex !== -1) {
        failing = {
          actionId: failingAction.id,
          moveId: move.id,
          isPlan: move.isPlan,
          anchor: move.steps.length > core.drill.ROWS_PER_PAGE ? { edge: 'center', index: stepIndex } : undefined,
        }
        break
      }
    }
  }

  const moves = wantsMoves
    ? rawMoves.map(move => {
        const marks = core.moves.stepMarksOf(move)
        const isOpen = core.drill.isOpen(drill, move.id, move.isPlan)
        return {
          id: move.id,
          label: move.label,
          mark: move.mark,
          glyph: MARK_GLYPHS[move.mark],
          isPlan: move.isPlan,
          isOpen,
          marks,
          hoverSummary: isOpen ? [] : moveSummary(core, move, marks),
        }
      })
    : []

  let openMove = null
  const activeMove = wantsMoves ? rawMoves.find(move => core.drill.isOpen(drill, move.id, move.isPlan)) : undefined
  if (activeMove) {
    const marks = core.moves.stepMarksOf(activeMove)
    const shown = core.drill.shownOf(activeMove.steps, drill.pages, core.drill.pageSize(drill.pages), drill.anchor)
    const pressedAction = shown.steps.flatMap(step => step.actions).find(action => action.id === drill.actionId) ?? null
    const hasOpenDetail = shown.steps.some(step => step.id === drill.stepId)

    openMove = {
      id: activeMove.id,
      label: activeMove.label,
      isPlan: activeMove.isPlan,
      from: shown.from,
      totalSteps: activeMove.steps.length,
      hasEarlier: shown.hasEarlier,
      hasLater: shown.hasLater,
      isAnchored: drill.anchor !== undefined,
      steps: shown.steps.map(step => {
        const mark = marks[activeMove.steps.indexOf(step)] ?? 'planned'
        const isStepOpen = drill.stepId === step.id
        const detail = isStepOpen ? buildStepDetail(core, step, drill, activeMove.label) : null
        const inlineLearned = !hasOpenDetail ? learnedNote(core, step, activeMove.label) : ''
        const stepPressed = pressedAction && step.actions.includes(pressedAction) ? pressedAction : null
        const pressedText = stepPressed ? withOutcome(core.view.actionWords(stepPressed), stepPressed.outcome) : ''
        const pressedKey = stepPressed ? `${OUTCOME_GLYPHS[stepPressed.outcome]} ${pressedText}` : ''
        const litAction =
          stepPressed && !detail?.shownKeys.has(pressedKey)
            ? {
                id: stepPressed.id,
                glyph: OUTCOME_GLYPHS[stepPressed.outcome],
                outcome: stepPressed.outcome,
                text: pressedText,
              }
            : null
        return {
          id: step.id,
          title: step.title,
          mark,
          glyph: MARK_GLYPHS[mark],
          isOpen: isStepOpen,
          actionIds: step.actions.map(action => action.id),
          ribbon: buildRibbon(core, step, drill),
          inlineLearned,
          litAction,
          hoverSummary: detail ? [] : stepSummary(core, step, { moveLabel: activeMove.label, hasInlineLearned: Boolean(inlineLearned), litActionId: litAction?.id ?? '' }),
          detail: detail
            ? {
                learned: detail.learned,
                empty: detail.empty,
                hasEarlierParts: detail.hasEarlierParts,
                parts: detail.parts,
              }
            : null,
        }
      }),
    }
  }

  return {
    conversationId: record.conversationId,
    title: record.title || goal || record.conversationId,
    cwd: record.cwd || '',
    updatedAt: record.updatedAt,
    isWorking,
    archived: Boolean(record.archived),
    standing: stands,
    headline: headlineLine,
    ask: askLine,
    isAskOpen: Boolean(drill.isAskOpen),
    doing,
    goal,
    canArchive: isArchivable,
    notice: told,
    failing,
    moves,
    openMove,
    drill,
  }
}

export function projectOverview(core, sessions) {
  const items = sessions.map(record => {
    const projected = projectSession(core, record)
    return {
      conversationId: projected.conversationId,
      title: projected.title,
      updatedAt: projected.updatedAt,
      isWorking: projected.isWorking,
      archived: projected.archived,
      standing: projected.standing,
      headline: projected.headline,
      ask: projected.ask,
      doing: projected.doing,
      goal: projected.goal,
      canArchive: projected.canArchive,
      moves: projected.moves.map(move => ({
        id: move.id,
        label: move.label,
        mark: move.mark,
        glyph: move.glyph,
        marks: move.marks,
      })),
    }
  })
  items.sort((left, right) => {
    if (left.archived !== right.archived) return left.archived ? 1 : -1
    const orderDiff = (STANDING_ORDER[left.standing] ?? 99) - (STANDING_ORDER[right.standing] ?? 99)
    if (orderDiff !== 0) return orderDiff
    return Date.parse(right.updatedAt) - Date.parse(left.updatedAt)
  })
  return items
}

export function applyDrillAction(core, currentDrill, payload) {
  const drill = core.drill.drillFrom(currentDrill)
  const kind = payload?.action
  switch (kind) {
    case 'pressClose':
      return core.drill.pressClose()
    case 'pressNeeds':
      return core.drill.pressNeeds(drill)
    case 'pressStuck':
      return core.drill.pressStuck(String(payload.moveId ?? ''), String(payload.actionId ?? ''), payload.isPlan, payload.anchor)(drill)
    case 'pressMove':
      return core.drill.pressMove(String(payload.moveId ?? ''), payload.isPlan)(drill)
    case 'pressStep':
      return core.drill.pressStep(String(payload.stepId ?? ''), Array.isArray(payload.actionIds) ? payload.actionIds : undefined)(drill)
    case 'pressPart':
      return core.drill.pressPart(String(payload.partId ?? ''))(drill)
    case 'pressRun':
      return core.drill.pressRun(String(payload.runId ?? ''), String(payload.actionId ?? ''))(drill)
    case 'foldRun':
      return core.drill.foldRun(Array.isArray(payload.heldIds) ? payload.heldIds : [])(drill)
    case 'pressAction':
      return core.drill.pressAction(String(payload.actionId ?? ''))(drill)
    case 'showMore':
      return core.drill.showMore(drill)
    case 'showOlder':
      return core.drill.showOlder(drill)
    case 'anchorAt':
      return core.drill.anchorAt(payload.edge === 'start' || payload.edge === 'end' ? payload.edge : 'center', Number(payload.index ?? 0))(drill)
    default:
      return drill
  }
}

export function formatInlineMarkdown(core, projected) {
  if (!projected || typeof projected !== 'object') return ''
  const hasMoves = Array.isArray(projected.moves) && projected.moves.length > 0
  if (projected.standing === 'none' && !hasMoves && !projected.ask) return ''
  const topParts = [`**${projected.headline}**`]
  if (projected.doing && !projected.ask) topParts.push(projected.doing)
  if (projected.goal) topParts.push(`⚑ ${projected.goal}`)
  const lines = [topParts.join(' · ')]
  if (hasMoves) {
    const moveTokens = projected.moves.map(move =>
      move.mark === 'now' ? `**${move.glyph} ${move.label}**` : `${move.glyph} ${move.label}`
    )
    lines.push(moveTokens.join(' · '))
  }
  if (projected.ask) lines.push(`> ${projected.ask}`)
  return core.redact.redact(lines.join('\n'))
}
