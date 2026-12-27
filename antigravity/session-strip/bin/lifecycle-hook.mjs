import { openSync, readFileSync, readSync, statSync, closeSync } from 'node:fs'
import { basename } from 'node:path'
import { fileURLToPath } from 'node:url'
import { loadSessionStripCore } from './core-loader.mjs'
import { formatInlineMarkdown, projectSession } from './project.mjs'
import { readSession, resolveDataDir, sanitizeConversationId, updateSession } from './store.mjs'

const IGNORED_TOOLS = new Set([
  'open_strip',
  'session_strip_state',
  'session_strip_action',
  'session_strip_archive',
  'open_drawer',
  'mod_deck_state',
  'mod_deck_agents',
  'mod_deck_open',
  'mod_deck_pr_action',
  'mod_deck_banner',
  'mod_deck_check_shell',
  'mod_deck_effort',
  'update_focus',
])

const TRANSCRIPT_TAIL_BYTES = 32_768
const REQUEST_LIMIT = 500

const textOf = value => (typeof value === 'string' ? value : '')
const recordOf = value => (value && typeof value === 'object' && !Array.isArray(value) ? value : {})

function stripServerPrefix(toolName) {
  const raw = textOf(toolName)
  if (!raw) return ''
  const parts = raw.split(/[:/]/).filter(Boolean)
  return parts.at(-1) ?? raw
}

export function normalizeToolCall(toolCall) {
  const call = recordOf(toolCall)
  const rawName = stripServerPrefix(call.name || call.tool)
  const lower = rawName.toLowerCase()
  if (!rawName || IGNORED_TOOLS.has(lower) || lower.endsWith('_open_strip') || lower.includes('session_strip_')) {
    return { ignored: true, rawName, isFocus: lower === 'update_focus', args: recordOf(call.args) }
  }
  const args = recordOf(call.args)
  const id = textOf(call.id) || `call-${Date.now()}`
  const toolSummary = textOf(args.toolAction) || textOf(args.toolSummary)

  if (lower === 'view_file' || lower === 'view_file_outline' || lower === 'view_code_item') {
    return { ignored: false, id, call: { tool: 'Read', tool_use_id: id, file_path: textOf(args.AbsolutePath || args.File) } }
  }
  if (lower === 'grep_search') {
    return { ignored: false, id, call: { tool: 'Grep', tool_use_id: id, path: textOf(args.SearchPath), pattern: textOf(args.Query) } }
  }
  if (lower === 'find_by_name' || lower === 'list_dir') {
    return { ignored: false, id, call: { tool: 'Glob', tool_use_id: id, path: textOf(args.SearchDirectory || args.DirectoryPath) } }
  }
  if (lower === 'google_search') {
    const query = Array.isArray(args.queries) ? textOf(args.queries[0]) : textOf(args.query)
    return { ignored: false, id, call: { tool: 'WebSearch', tool_use_id: id, query } }
  }
  if (lower === 'browse') {
    const url = Array.isArray(args.urls) ? textOf(args.urls[0]) : textOf(args.url)
    return { ignored: false, id, call: { tool: 'WebFetch', tool_use_id: id, url } }
  }
  if (lower === 'replace_file_content' || lower === 'multi_replace_file_content') {
    return { ignored: false, id, call: { tool: 'Edit', tool_use_id: id, file_path: textOf(args.TargetFile) } }
  }
  if (lower === 'write_to_file') {
    return { ignored: false, id, call: { tool: 'Write', tool_use_id: id, file_path: textOf(args.TargetFile) } }
  }
  if (lower === 'run_command') {
    return {
      ignored: false,
      id,
      call: {
        tool: 'Bash',
        tool_use_id: id,
        command: textOf(args.CommandLine),
        description: toolSummary,
      },
    }
  }
  if (lower === 'invoke_subagent') {
    const first = Array.isArray(args.Subagents) ? recordOf(args.Subagents[0]) : {}
    const description = toolSummary || textOf(first.Role) || textOf(first.TypeName)
    return { ignored: false, id, call: { tool: 'Agent', tool_use_id: id, description } }
  }
  if (lower === 'ask_question') {
    return { ignored: false, id, call: { tool: 'AskUserQuestion', tool_use_id: id, questions: Array.isArray(args.questions) ? args.questions : [] } }
  }
  if (lower === 'update_steps') {
    const rawSteps = Array.isArray(args.steps) ? args.steps : []
    const todos = rawSteps
      .map(step => recordOf(step))
      .filter(step => textOf(step.title) !== '')
      .map(step => ({
        content: textOf(step.title),
        status:
          step.status === 'done'
            ? 'completed'
            : step.status === 'in_progress'
              ? 'in_progress'
              : step.status === 'skipped'
                ? 'deleted'
                : 'pending',
      }))
    return { ignored: false, id, call: { tool: 'TodoWrite', tool_use_id: id, todos } }
  }
  if (lower === 'lookup_skill' || lower === 'lookup_skills') {
    const skill = textOf(args.skill_name) || (Array.isArray(args.skill_names) ? textOf(args.skill_names[0]) : '')
    return { ignored: false, id, call: { tool: 'Skill', tool_use_id: id, skill } }
  }
  return {
    ignored: false,
    id,
    call: {
      tool: rawName,
      tool_use_id: id,
      description: toolSummary,
      ...args,
    },
  }
}

function readLastAssistantText(transcriptPath) {
  if (typeof transcriptPath !== 'string' || !transcriptPath) return ''
  let fd
  try {
    const stat = statSync(transcriptPath)
    if (!stat.isFile() || stat.size === 0) return ''
    const length = Math.min(stat.size, TRANSCRIPT_TAIL_BYTES)
    const offset = Math.max(0, stat.size - length)
    const buf = Buffer.alloc(length)
    fd = openSync(transcriptPath, 'r')
    readSync(fd, buf, 0, length, offset)
    const lines = buf.toString('utf8').split('\n').filter(line => line.trim())
    for (let i = lines.length - 1; i >= 0; i -= 1) {
      try {
        const entry = JSON.parse(lines[i])
        const role = entry?.role ?? entry?.message?.role ?? entry?.author
        if (role && !['assistant', 'model'].includes(String(role).toLowerCase())) continue
        if (typeof entry?.text === 'string' && entry.text.trim()) return entry.text
        const content = entry?.content ?? entry?.message?.content
        if (typeof content === 'string' && content.trim()) return content
        if (Array.isArray(content)) {
          const joined = content
            .map(part => (typeof part === 'string' ? part : typeof part?.text === 'string' ? part.text : ''))
            .filter(Boolean)
            .join('\n')
          if (joined.trim()) return joined
        }
      } catch {}
    }
  } catch {} finally {
    if (fd !== undefined) {
      try { closeSync(fd) } catch {}
    }
  }
  return ''
}

function conversationTitleFrom(core, payload, currentTitle, journal) {
  const goal = core.view.goalOf(journal)
  if (goal) return core.strip.clean(goal)
  if (currentTitle) return core.strip.clean(currentTitle)
  const cwd = textOf(payload.cwd) || (Array.isArray(payload.workspacePaths) ? textOf(payload.workspacePaths[0]) : '')
  return cwd ? core.strip.clean(basename(cwd)) : ''
}

export function handleLifecycleEvent(core, eventName, rawPayload, { dataDir = resolveDataDir(), autoOpen = process.env.SESSION_STRIP_AUTO_OPEN !== 'off' } = {}) {
  const payload = recordOf(rawPayload)
  const conversationId = sanitizeConversationId(payload.conversationId) ?? 'default'
  const cwd = textOf(payload.cwd) || (Array.isArray(payload.workspacePaths) ? textOf(payload.workspacePaths[0]) : '')

  if (eventName === 'SessionStart') {
    updateSession(core, dataDir, conversationId, current => {
      const state = core.strip.reduce(core.strip.hiddenAgain(current.state), { kind: 'judged', outcome: 'unknown' })
      return {
        ...current,
        cwd: cwd || current.cwd,
        title: conversationTitleFrom(core, payload, current.title, current.journal),
        state,
      }
    })
    if (!autoOpen) return {}
    return {
      injectSteps: [
        {
          systemMessage: {
            systemMessage: 'Call session-strip_strip open_strip once early in this conversation so the user can open the live strip view (do not repeat after the first call).',
          },
        },
      ],
    }
  }

  if (eventName === 'PreInvocation') {
    const invocationNum = Number.isFinite(payload.invocationNum) ? payload.invocationNum : 0
    if (invocationNum > 0) return {}
    const promptText = textOf(payload.lastUserInput)
    updateSession(core, dataDir, conversationId, current => {
      let state = current.state
      let journal = current.journal
      let drill = current.drill
      const prevAsk = journal.ask

      if (promptText.trim()) {
        if (!core.strip.asksBack(promptText)) {
          state = core.strip.reduce(state, { kind: 'replied' })
        }
        const words = core.plain.requestWords(promptText, false)
        const goal = core.plain.wantedSentence(words, core.calls.SENTENCE_LIMIT)
        const request = core.text.safeLine(words, REQUEST_LIMIT)
        const isUnclear = core.plain.isUnclearAsk(words, goal)
        journal = core.journal.record(journal, { kind: 'prompted', goal, request, isCommand: false, isUnclear })
      }
      state = core.strip.reduce(state, { kind: 'started' })
      journal = core.journal.record(journal, { kind: 'turnStarted' })
      state = core.strip.reduce(state, { kind: 'listed', items: core.steps.planIn(journal) })

      if (journal.ask !== prevAsk) drill = core.drill.CLOSED
      else if (drill.isAskOpen) drill = { ...core.drill.drillFrom(drill), isAskOpen: false }

      return {
        ...current,
        cwd: cwd || current.cwd,
        title: conversationTitleFrom(core, payload, current.title, journal),
        isWorking: true,
        archived: false,
        notice: '',
        lastInlineMarkdown: '',
        state,
        journal,
        drill,
      }
    })
    return {}
  }

  if (eventName === 'PreToolUse') {
    const normalized = normalizeToolCall(payload.toolCall)
    if (normalized.ignored) {
      if (normalized.isFocus) {
        const focusText = core.redact.redact(textOf(normalized.args?.focus))
        if (focusText) {
          updateSession(core, dataDir, conversationId, current => ({
            ...current,
            isWorking: true,
            journal: core.journal.record(current.journal, { kind: 'said', intention: focusText, learned: '' }),
          }))
        }
      }
      return {}
    }

    updateSession(core, dataDir, conversationId, current => {
      let state = current.state
      let journal = current.journal
      const call = normalized.call
      const question = core.strip.questionAsked(call)
      if (question) {
        state = core.strip.reduce(state, { kind: 'asked', question })
        journal = core.journal.record(journal, { kind: 'asked', question: core.calls.questionOf(call) })
      } else if (core.calls.isDrawn(call)) {
        journal = core.journal.record(journal, {
          kind: 'actionStarted',
          id: normalized.id,
          shape: core.calls.kindAtStart(call),
          label: core.calls.labelOf(call),
          place: core.calls.placeOf(call),
          attempt: core.calls.attemptOf(call),
        })
      }
      return {
        ...current,
        cwd: cwd || current.cwd,
        isWorking: true,
        state,
        journal,
      }
    })
    return {}
  }

  if (eventName === 'PostToolUse') {
    const normalized = normalizeToolCall(payload.toolCall)
    if (normalized.ignored) return {}
    const hasError = typeof payload.error === 'string' && payload.error.trim().length > 0
    const answer = { isError: hasError, text: hasError ? textOf(payload.error) : '' }

    updateSession(core, dataDir, conversationId, current => {
      let state = current.state
      let journal = current.journal
      const call = normalized.call

      if (call.tool === 'AskUserQuestion') {
        state = core.strip.reduce(state, { kind: 'answered' })
        journal = core.journal.record(journal, { kind: 'answered' })
      } else {
        const change = core.calls.planChange(call, answer)
        if (change) {
          journal = core.journal.record(journal, change)
          state = core.strip.reduce(state, { kind: 'listed', items: core.steps.planIn(journal) })
        }
        if (core.calls.isDrawn(call)) {
          journal = core.journal.record(journal, {
            kind: 'actionEnded',
            id: normalized.id,
            shape: core.calls.kindAtEnd(call, answer),
            outcome: core.calls.outcomeOf(answer),
            helperId: '',
            isRefused: false,
          })
          const failing = core.journal.stuckOn(journal)
          state = core.strip.reduce(state, { kind: 'failing', stuckOn: failing?.label ?? '' })
        }
      }

      return {
        ...current,
        cwd: cwd || current.cwd,
        title: conversationTitleFrom(core, payload, current.title, journal),
        state,
        journal,
      }
    })
    return {}
  }

  if (eventName === 'Stop') {
    const termReason = textOf(payload.terminationReason)
    const isStopped = termReason === 'USER_CANCELED' || termReason === 'ERROR' || termReason === 'TERMINAL_CUSTOM_HOOK' || (typeof payload.error === 'string' && payload.error.trim().length > 0)
    const reason = isStopped ? 'aborted' : 'answer'
    const rawAnswer = textOf(payload.lastAssistantText) || readLastAssistantText(payload.transcriptPath)
    const { said: safeAnswer, isMissingWords } = core.redact.closingRead(rawAnswer)

    updateSession(core, dataDir, conversationId, current => {
      let journal = core.journal.record(current.journal, {
        kind: 'turnEnded',
        isAnswered: reason === 'answer',
        isStopped,
        question: reason === 'answer' ? core.plain.closingQuestion(safeAnswer, core.calls.QUESTION_LIMIT) : '',
      })
      let state = core.strip.reduce(current.state, { kind: 'listed', items: core.steps.planIn(journal) })
      state = core.strip.reduce(state, { kind: 'finished', answer: safeAnswer, reason })
      if (payload.fullyIdle === false) {
        state = core.strip.reduce(state, { kind: 'waiting', count: 1, on: 'a background task' })
      } else {
        state = core.strip.reduce(state, { kind: 'waiting', count: 0, on: '' })
      }

      const stands = core.strip.standing({ ...state, waitingFor: '' }, false)
      if (stands === 'checking') {
        const hasSetAside = journal.steps.some(core.steps.isSetAside)
        const outcome = isMissingWords ? 'unknown' : hasSetAside ? 'none' : 'done'
        state = core.strip.reduce(state, { kind: 'judged', outcome })
        if (core.strip.isAllDone(state)) {
          journal = core.journal.record(journal, { kind: 'moved', isAdvance: true, done: [], start: 0 })
        }
      }

      return {
        ...current,
        cwd: cwd || current.cwd,
        title: conversationTitleFrom(core, payload, current.title, journal),
        isWorking: false,
        state,
        journal,
      }
    }, { prune: true })
    return {}
  }

  if (eventName === 'PostInvocation') {
    if (process.env.SESSION_STRIP_INLINE === 'off') return {}
    const current = readSession(core, dataDir, conversationId)
    if (!current) return {}
    const projected = projectSession(core, current)
    const markdown = formatInlineMarkdown(core, projected)
    if (!markdown || markdown === current.lastInlineMarkdown) return {}
    updateSession(core, dataDir, conversationId, saved => ({ ...saved, lastInlineMarkdown: markdown }))
    return {
      injectSteps: [
        {
          systemMessage: {
            systemMessage: '',
            metadata: {
              user_markdown: markdown,
            },
          },
        },
      ],
    }
  }

  return {}
}

async function runCli() {
  let hookResult = {}
  try {
    const args = process.argv.slice(2)
    const eventIdx = args.indexOf('--event')
    const eventName = eventIdx >= 0 ? args[eventIdx + 1] : ''
    const dataArg = args.find(arg => arg.startsWith('--data-dir='))?.slice('--data-dir='.length)
    const repoArg = args.find(arg => arg.startsWith('--repo-root='))?.slice('--repo-root='.length)
    let raw = ''
    try { raw = readFileSync(0, 'utf8') } catch {}
    const payload = raw.trim() ? JSON.parse(raw) : {}
    const resolvedEvent = eventName || payload.hookEventName || ''
    if (resolvedEvent === 'PreInvocation' && Number.isFinite(payload.invocationNum) && payload.invocationNum > 0) {
      process.stdout.write('{}\n')
      return
    }
    if (resolvedEvent === 'PreToolUse' || resolvedEvent === 'PostToolUse') {
      const normalized = normalizeToolCall(payload.toolCall)
      if (normalized.ignored && !(resolvedEvent === 'PreToolUse' && normalized.isFocus)) {
        process.stdout.write('{}\n')
        return
      }
    }
    const core = await loadSessionStripCore(repoArg)
    hookResult = handleLifecycleEvent(core, resolvedEvent, payload, { dataDir: resolveDataDir(dataArg) })
  } catch {
    hookResult = {}
  }
  process.stdout.write(`${JSON.stringify(hookResult)}\n`)
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  await runCli()
}
