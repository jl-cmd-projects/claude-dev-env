import { readFileSync, realpathSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { createInterface } from 'node:readline'
import { loadSessionStripCore } from './core-loader.mjs'
import { applyDrillAction, projectOverview, projectSession } from './project.mjs'
import { listSessions, readSession, readUiPrefs, resolveDataDir, sanitizeConversationId, updateSession, updateUiPrefs } from './store.mjs'

const serverDir = realpathSync(import.meta.dirname)
const pluginRoot = resolve(serverDir, '..')
const args = process.argv.slice(2)
const argValue = name => args.find(arg => arg.startsWith(`${name}=`))?.slice(name.length + 1)
const dataDir = resolveDataDir(argValue('--data-dir'))
const repoRoot = argValue('--repo-root') || undefined
const htmlPath = resolve(process.env.SESSION_STRIP_HTML ?? join(pluginRoot, 'strip.html'))

const core = await loadSessionStripCore(repoRoot)

const APP_URI = 'ui://session-strip/strip.html'
const PROTOCOL_VERSION = '2025-03-26'
const HOST_CONVERSATION_KEY = 'antigravity.google/conversation_id'

const conversationIdProperty = {
  type: 'string',
  pattern: '^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$',
  description: 'Antigravity conversation id. The host supplies it when omitted.',
}

const TOOLS = [
  {
    name: 'open_strip',
    title: 'Session Strip',
    description: 'Open the live strip view showing current conversation progress, moves, action dots, hover popovers, drill-down details, and all-session overview.',
    inputSchema: {
      type: 'object',
      properties: { conversationId: conversationIdProperty },
      additionalProperties: false,
    },
    _meta: {
      ui: { resourceUri: APP_URI },
      'com.google.antigravity/ui': {
        entrypoints: [
          { type: 'aux_pane', title: 'Session Strip', hideFloatingComposer: true, tabKey: 'resourceUri' },
          { type: 'global', title: 'Session Strip' },
        ],
      },
    },
  },
  {
    name: 'session_strip_state',
    title: 'Read Session Strip state',
    description: 'Read the projected live Session Strip state for the active conversation and overview of all tracked conversations.',
    inputSchema: {
      type: 'object',
      properties: {
        conversationId: conversationIdProperty,
        viewMode: { type: 'string', enum: ['single', 'overview'] },
      },
      additionalProperties: false,
    },
    _meta: { ui: { visibility: ['app', 'model'] } },
  },
  {
    name: 'session_strip_action',
    title: 'Interact with Session Strip',
    description: 'Apply a drill-down, unfold/fold, paging, view-mode, or conversation-selection action and persist it across reloads.',
    inputSchema: {
      type: 'object',
      properties: {
        conversationId: conversationIdProperty,
        action: {
          type: 'string',
          enum: [
            'pressMove',
            'pressStep',
            'pressPart',
            'pressRun',
            'foldRun',
            'pressAction',
            'pressNeeds',
            'pressStuck',
            'pressClose',
            'showMore',
            'showOlder',
            'anchorAt',
            'setViewMode',
            'selectConversation',
          ],
        },
        moveId: { type: 'string' },
        isPlan: { type: 'boolean' },
        stepId: { type: 'string' },
        actionIds: { type: 'array', items: { type: 'string' } },
        partId: { type: 'string' },
        runId: { type: 'string' },
        actionId: { type: 'string' },
        heldIds: { type: 'array', items: { type: 'string' } },
        edge: { type: 'string', enum: ['start', 'end', 'center'] },
        index: { type: 'integer' },
        anchor: {
          type: 'object',
          properties: {
            edge: { type: 'string', enum: ['start', 'end', 'center'] },
            index: { type: 'integer' },
          },
          additionalProperties: false,
        },
        viewMode: { type: 'string', enum: ['single', 'overview'] },
        targetConversationId: conversationIdProperty,
      },
      required: ['action'],
      additionalProperties: false,
    },
    _meta: { ui: { visibility: ['app'] } },
  },
  {
    name: 'session_strip_archive',
    title: 'Archive or restore a done session',
    description: 'Archive a finished session from the strip or restore an archived session.',
    inputSchema: {
      type: 'object',
      properties: {
        conversationId: conversationIdProperty,
        restore: { type: 'boolean' },
      },
      additionalProperties: false,
    },
    _meta: { ui: { visibility: ['app'] } },
  },
]

function resolveConversationId(callMeta, toolArgs) {
  const fromArgs = sanitizeConversationId(toolArgs?.conversationId)
  if (fromArgs) return fromArgs
  const fromHost = sanitizeConversationId(callMeta?.[HOST_CONVERSATION_KEY])
  if (fromHost) return fromHost
  const prefs = readUiPrefs(dataDir)
  if (prefs.selectedConversationId) return prefs.selectedConversationId
  const sessions = listSessions(core, dataDir)
  return sessions[0]?.conversationId ?? 'default'
}

function buildPayload(activeConversationId) {
  const prefs = readUiPrefs(dataDir)
  const sessions = listSessions(core, dataDir)
  const targetId = activeConversationId || prefs.selectedConversationId || sessions[0]?.conversationId || 'default'
  const currentRecord = readSession(core, dataDir, targetId)
  const current = projectSession(core, currentRecord)
  const overview = projectOverview(core, sessions)
  return {
    ok: true,
    activeConversationId: targetId,
    viewMode: prefs.viewMode,
    current,
    overview,
    updatedAt: new Date().toISOString(),
  }
}

const jsonResult = (data, text) => ({
  content: [{ type: 'text', text: text ?? JSON.stringify(data) }],
  structuredContent: data,
})
const send = message => process.stdout.write(`${JSON.stringify(message)}\n`)
const reply = (id, result) => send({ jsonrpc: '2.0', id, result })
const fail = (id, code, message) => send({ jsonrpc: '2.0', id, error: { code, message } })

async function handleRequest(msg) {
  if (!msg || typeof msg !== 'object' || Array.isArray(msg) || msg.id === undefined) return
  const { id, method, params = {} } = msg
  try {
    if (method === 'initialize') {
      return reply(id, {
        protocolVersion: params.protocolVersion ?? PROTOCOL_VERSION,
        capabilities: { tools: {}, resources: {} },
        serverInfo: { name: 'session-strip', version: '0.1.0' },
      })
    }
    if (method === 'ping') return reply(id, {})
    if (method === 'tools/list') return reply(id, { tools: TOOLS })
    if (method === 'resources/list') {
      return reply(id, {
        resources: [{ uri: APP_URI, name: 'Session Strip', mimeType: 'text/html;profile=mcp-app' }],
      })
    }
    if (method === 'resources/read') {
      if (params.uri !== APP_URI) return fail(id, -32002, `Unknown resource: ${params.uri}`)
      return reply(id, {
        contents: [
          {
            uri: APP_URI,
            mimeType: 'text/html;profile=mcp-app',
            text: readFileSync(htmlPath, 'utf8'),
            _meta: { ui: { prefersBorder: false } },
          },
        ],
      })
    }
    if (method !== 'tools/call') return fail(id, -32601, `Method not found: ${method}`)

    const { name, arguments: toolArgs = {}, _meta: callMeta } = params
    const conversationId = resolveConversationId(callMeta, toolArgs)

    if (name === 'open_strip' || name === 'session_strip_state') {
      if (toolArgs.viewMode === 'single' || toolArgs.viewMode === 'overview') {
        updateUiPrefs(dataDir, { viewMode: toolArgs.viewMode })
      }
      const payload = buildPayload(conversationId)
      return reply(id, jsonResult(payload, `${payload.current.headline}${payload.current.goal ? ` — ${payload.current.goal}` : ''}`))
    }

    if (name === 'session_strip_action') {
      if (toolArgs.action === 'setViewMode') {
        updateUiPrefs(dataDir, { viewMode: toolArgs.viewMode === 'overview' ? 'overview' : 'single' })
        const payload = buildPayload(conversationId)
        return reply(id, jsonResult(payload, `Switched to ${payload.viewMode} view.`))
      }
      if (toolArgs.action === 'selectConversation') {
        const picked = sanitizeConversationId(toolArgs.targetConversationId) ?? conversationId
        updateUiPrefs(dataDir, { viewMode: 'single', selectedConversationId: picked })
        const payload = buildPayload(picked)
        return reply(id, jsonResult(payload, `Switched view to ${picked}.`))
      }
      updateSession(core, dataDir, conversationId, current => ({
        ...current,
        drill: applyDrillAction(core, current.drill, toolArgs),
      }))
      const payload = buildPayload(conversationId)
      return reply(id, jsonResult(payload, `Applied ${toolArgs.action}.`))
    }

    if (name === 'session_strip_archive') {
      const restore = Boolean(toolArgs.restore)
      updateSession(core, dataDir, conversationId, current => {
        const stands = core.strip.standing(current.state, current.isWorking)
        if (!restore && stands !== 'done') {
          return { ...current, notice: 'Not archived: session is not finished yet.' }
        }
        return {
          ...current,
          archived: !restore,
          notice: restore ? 'Session restored.' : 'Session archived.',
        }
      })
      const payload = buildPayload(conversationId)
      return reply(id, jsonResult(payload, payload.current.notice))
    }

    return fail(id, -32601, `Unknown tool: ${name}`)
  } catch (error) {
    return fail(id, -32603, core.text.clip(core.redact.redact(String(error)), 200))
  }
}

createInterface({ input: process.stdin, crlfDelay: Infinity }).on('line', line => {
  if (!line.trim()) return
  try { void handleRequest(JSON.parse(line)) } catch {}
})
