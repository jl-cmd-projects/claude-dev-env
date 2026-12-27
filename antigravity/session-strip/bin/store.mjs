import { randomBytes } from 'node:crypto'
import { closeSync, existsSync, mkdirSync, openSync, readdirSync, readFileSync, renameSync, statSync, unlinkSync, writeFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { join, resolve } from 'node:path'

export const SAFE_CONVERSATION_ID = /^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/
const MAX_SESSIONS = 50
const SESSION_TTL_MS = 7 * 24 * 60 * 60_000
const LOCK_RETRY_MS = 10
const LOCK_STALE_MS = 10_000
const LOCK_TIMEOUT_MS = 3_000
const sleepBuf = new Int32Array(new SharedArrayBuffer(4))

export function resolveDataDir(explicitDir) {
  if (explicitDir) return resolve(explicitDir)
  if (process.env.PLUGIN_DATA) return resolve(process.env.PLUGIN_DATA)
  if (process.env.SESSION_STRIP_DATA_DIR) return resolve(process.env.SESSION_STRIP_DATA_DIR)
  return join(homedir(), '.gemini', 'antigravity', 'plugin_data', 'session-strip')
}

export function sanitizeConversationId(raw) {
  if (typeof raw !== 'string') return null
  const trimmed = raw.trim()
  if (!trimmed) return null
  const tail = trimmed.split('/').filter(Boolean).at(-1) ?? trimmed
  if (SAFE_CONVERSATION_ID.test(tail)) return tail
  const normalized = tail.replace(/[^A-Za-z0-9._-]/g, '_').slice(0, 128)
  return SAFE_CONVERSATION_ID.test(normalized) ? normalized : null
}

function readJson(file, fallback) {
  try {
    return JSON.parse(readFileSync(file, 'utf8'))
  } catch {
    return fallback
  }
}

function writeJsonAtomic(file, value) {
  mkdirSync(resolve(file, '..'), { recursive: true })
  const tempPath = `${file}.${process.pid}.${randomBytes(6).toString('hex')}.tmp`
  try {
    writeFileSync(tempPath, JSON.stringify(value, null, 2), 'utf8')
    renameSync(tempPath, file)
  } catch (error) {
    try { unlinkSync(tempPath) } catch {}
    throw error
  }
}

function withFileLock(file, fn) {
  mkdirSync(resolve(file, '..'), { recursive: true })
  const lockPath = `${file}.lock`
  const owner = `${process.pid}:${randomBytes(8).toString('hex')}`
  const deadline = Date.now() + LOCK_TIMEOUT_MS
  let hasLock = false
  while (!hasLock) {
    try {
      const fd = openSync(lockPath, 'wx')
      try { writeFileSync(fd, owner, 'utf8') } finally { closeSync(fd) }
      hasLock = true
    } catch (error) {
      if (error?.code !== 'EEXIST') throw error
      try {
        const stat = statSync(lockPath)
        const holder = readFileSync(lockPath, 'utf8')
        const holderPid = Number.parseInt(holder.split(':')[0] ?? '', 10)
        let isHolderAlive = true
        if (Number.isInteger(holderPid) && holderPid > 0) {
          try { process.kill(holderPid, 0) } catch (killErr) { isHolderAlive = killErr?.code !== 'ESRCH' }
        }
        if (!isHolderAlive || Date.now() - stat.mtimeMs > LOCK_STALE_MS) {
          if (readFileSync(lockPath, 'utf8') === holder) unlinkSync(lockPath)
          continue
        }
      } catch {}
      if (Date.now() >= deadline) throw new Error(`Lock timeout: ${lockPath}`)
      Atomics.wait(sleepBuf, 0, 0, LOCK_RETRY_MS)
    }
  }
  try {
    return fn()
  } finally {
    try { if (readFileSync(lockPath, 'utf8') === owner) unlinkSync(lockPath) } catch {}
  }
}

export function sanitizeJournal(core, journal) {
  const { redact } = core.redact
  const cleanText = value => (typeof value === 'string' ? redact(value) : '')
  const base = journal && typeof journal === 'object' ? journal : core.steps.EMPTY_JOURNAL
  return {
    ...core.steps.EMPTY_JOURNAL,
    ...base,
    request: cleanText(base.request),
    goal: cleanText(base.goal),
    asked: cleanText(base.asked),
    adds: cleanText(base.adds),
    doing: cleanText(base.doing),
    learned: cleanText(base.learned),
    question: cleanText(base.question),
    waitingFor: cleanText(base.waitingFor),
    now: {
      sentence: cleanText(base.now?.sentence),
      age: Number.isFinite(base.now?.age) ? base.now.age : 0,
    },
    moves: Array.isArray(base.moves)
      ? base.moves.map(move => ({
          label: cleanText(move?.label),
          stepIds: Array.isArray(move?.stepIds) ? move.stepIds.filter(id => typeof id === 'string') : [],
        }))
      : [],
    steps: Array.isArray(base.steps)
      ? base.steps.map(step => ({
          ...step,
          title: cleanText(step?.title),
          short: cleanText(step?.short),
          learned: cleanText(step?.learned),
        }))
      : [],
    actions: Array.isArray(base.actions)
      ? base.actions.map(action => ({
          ...action,
          label: cleanText(action?.label),
          place: cleanText(action?.place),
        }))
      : [],
  }
}

export function emptyRecord(core, conversationId, cwd = '') {
  return {
    version: 1,
    conversationId,
    title: '',
    cwd: typeof cwd === 'string' ? core.redact.redact(cwd) : '',
    isWorking: false,
    archived: false,
    notice: '',
    lastInlineMarkdown: '',
    updatedAt: new Date().toISOString(),
    state: core.strip.EMPTY,
    journal: core.steps.EMPTY_JOURNAL,
    drill: core.drill.CLOSED,
  }
}

export function sanitizeRecord(core, record, conversationId) {
  const fallback = emptyRecord(core, conversationId)
  if (!record || typeof record !== 'object') return fallback
  const state = core.strip.hiddenAgain({
    ...core.strip.EMPTY,
    ...(record.state && typeof record.state === 'object' ? record.state : {}),
  })
  const journal = sanitizeJournal(core, record.journal)
  const drill = core.drill.drillFrom(record.drill && typeof record.drill === 'object' ? record.drill : {})
  return {
    version: 1,
    conversationId,
    title: core.strip.clean(record.title ?? ''),
    cwd: typeof record.cwd === 'string' ? core.redact.redact(record.cwd) : '',
    isWorking: Boolean(record.isWorking),
    archived: Boolean(record.archived),
    notice: core.redact.redact(typeof record.notice === 'string' ? record.notice : ''),
    lastInlineMarkdown: core.redact.redact(typeof record.lastInlineMarkdown === 'string' ? record.lastInlineMarkdown : ''),
    updatedAt: typeof record.updatedAt === 'string' ? record.updatedAt : new Date().toISOString(),
    state,
    journal,
    drill,
  }
}

function sessionsDir(dataDir) {
  return join(dataDir, 'sessions')
}

function sessionPath(dataDir, conversationId) {
  return join(sessionsDir(dataDir), `${conversationId}.json`)
}

export function readSession(core, dataDir, conversationId) {
  const safeId = sanitizeConversationId(conversationId)
  if (!safeId) return null
  const file = sessionPath(dataDir, safeId)
  if (!existsSync(file)) return emptyRecord(core, safeId)
  return sanitizeRecord(core, readJson(file, null), safeId)
}

export function updateSession(core, dataDir, conversationId, updater, { prune = false } = {}) {
  const safeId = sanitizeConversationId(conversationId)
  if (!safeId) return null
  const file = sessionPath(dataDir, safeId)
  return withFileLock(file, () => {
    const current = existsSync(file) ? sanitizeRecord(core, readJson(file, null), safeId) : emptyRecord(core, safeId)
    const nextRaw = updater(current)
    const next = sanitizeRecord(core, { ...nextRaw, updatedAt: new Date().toISOString() }, safeId)
    writeJsonAtomic(file, next)
    if (prune) pruneSessions(dataDir)
    return next
  })
}

export function listSessions(core, dataDir) {
  const dir = sessionsDir(dataDir)
  if (!existsSync(dir)) return []
  const now = Date.now()
  const candidates = []
  for (const name of readdirSync(dir)) {
    if (!name.endsWith('.json')) continue
    const safeId = sanitizeConversationId(name.slice(0, -5))
    if (!safeId) continue
    try {
      const file = join(dir, name)
      const stat = statSync(file)
      if (now - stat.mtimeMs > SESSION_TTL_MS) continue
      candidates.push({ safeId, file, mtimeMs: stat.mtimeMs })
    } catch {}
  }
  candidates.sort((left, right) => right.mtimeMs - left.mtimeMs)
  const out = []
  for (const item of candidates.slice(0, MAX_SESSIONS)) {
    const rec = sanitizeRecord(core, readJson(item.file, null), item.safeId)
    const ts = Date.parse(rec.updatedAt)
    if (Number.isFinite(ts) && now - ts > SESSION_TTL_MS) continue
    out.push(rec)
  }
  out.sort((left, right) => Date.parse(right.updatedAt) - Date.parse(left.updatedAt))
  return out
}

function pruneSessions(dataDir) {
  const dir = sessionsDir(dataDir)
  if (!existsSync(dir)) return
  try {
    const entries = readdirSync(dir)
      .filter(name => name.endsWith('.json'))
      .map(name => {
        const file = join(dir, name)
        const stat = statSync(file)
        return { file, mtimeMs: stat.mtimeMs }
      })
      .sort((a, b) => b.mtimeMs - a.mtimeMs)
    const cutoff = Date.now() - SESSION_TTL_MS
    for (let i = 0; i < entries.length; i += 1) {
      if (i >= MAX_SESSIONS || entries[i].mtimeMs < cutoff) {
        try { unlinkSync(entries[i].file) } catch {}
      }
    }
  } catch {}
}

const PREFS_FILE = 'ui-prefs.json'

export function readUiPrefs(dataDir) {
  const raw = readJson(join(dataDir, PREFS_FILE), {})
  const viewMode = raw?.viewMode === 'overview' ? 'overview' : 'single'
  const selectedConversationId = sanitizeConversationId(raw?.selectedConversationId) ?? ''
  return { viewMode, selectedConversationId }
}

export function updateUiPrefs(dataDir, patch) {
  const file = join(dataDir, PREFS_FILE)
  return withFileLock(file, () => {
    const current = readUiPrefs(dataDir)
    const next = {
      viewMode: patch.viewMode === 'overview' ? 'overview' : patch.viewMode === 'single' ? 'single' : current.viewMode,
      selectedConversationId:
        patch.selectedConversationId !== undefined
          ? (sanitizeConversationId(patch.selectedConversationId) ?? '')
          : current.selectedConversationId,
    }
    writeJsonAtomic(file, next)
    return next
  })
}
