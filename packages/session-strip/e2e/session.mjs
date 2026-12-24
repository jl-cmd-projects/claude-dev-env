import { spawn } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { stopLeftovers, stopWindowsTree } from './processes.mjs'

const HERE = path.dirname(fileURLToPath(import.meta.url))
export const PLUGIN = path.resolve(HERE, '..')
export const TEST_KEY = 'test-key-not-a-secret'
const WAIT_MS = 45_000
const BAND = { hasSurvey: false, isCollapsed: false, isWorking: true, maxRows: 24, bodyColumns: 100, scroll: { offset: 0, bodyRows: 24 }, view: {} }

export const sleep = ms => new Promise(resolve => setTimeout(resolve, ms))

export async function until(what, read, timeout = WAIT_MS, every = 100) {
  const end = Date.now() + timeout
  for (;;) {
    const held = await read()
    if (held) return held
    if (Date.now() > end) throw new Error(`timed out waiting for ${what}`)
    await sleep(every)
  }
}

export function cleanups(t) {
  const closers = []
  t.after(async () => {
    const failures = []
    for (const close of closers.toReversed()) {
      try {
        await close()
      } catch (error) {
        failures.push(error)
      }
    }
    if (failures.length > 0) throw new AggregateError(failures, `cleanup failed: ${failures.map(error => error.message).join('; ')}`)
  })
  return close => closers.push(close)
}

export function sandbox(defer) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'session-strip-e2e-'))
  const sweeper = spawn(process.execPath, [path.join(HERE, 'sweeper.mjs'), root], { detached: true, windowsHide: true, stdio: ['pipe', 'ignore', 'ignore'] })
  sweeper.unref()
  sweeper.stdin.unref()
  defer(async () => {
    await stopLeftovers(root)
    fs.rmSync(root, { recursive: true, force: true, maxRetries: 20, retryDelay: 100 })
    sweeper.kill()
  })
  const work = path.join(root, 'work')
  const home = path.join(root, 'home')
  fs.mkdirSync(path.join(home, '.claude'), { recursive: true })
  fs.mkdirSync(work)
  const tell = word => pid => sweeper.stdin.write(`${word} ${pid}\n`)
  return { root, work, home, owns: tell('started'), exited: tell('exited') }
}

export const environment = (box, model, tasks = 'todo') => ({
  CLAUDE_CODE_ENABLE_TODO_TOOLS: '1',
  CLAUDE_CODE_ENABLE_TASKS: tasks === 'todo' ? 'false' : 'true',
  PATH: process.env.PATH,
  HOME: box.home,
  CLAUDE_CONFIG_DIR: path.join(box.home, '.claude'),
  CLAUDE_CODE_TMPDIR: box.root,
  ANTHROPIC_BASE_URL: model.url,
  ANTHROPIC_API_KEY: TEST_KEY,
  CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC: '1',
  DISABLE_TELEMETRY: '1',
  DISABLE_AUTOUPDATER: '1',
})

function wordsOf(node) {
  if (typeof node === 'string') return [node]
  if (!node) return []
  if (Array.isArray(node)) return node.flatMap(wordsOf)
  if (node.type === 'Svg') return []
  const children = node.children ?? []
  if (node.type === 'Button' && children.length === 0) return [String(node.props?.label ?? '')]
  return children.flatMap(wordsOf)
}

export const textIn = tree => wordsOf(tree).join(' ').replace(/\s+/g, ' ').trim()

export function nodesOf(node, found = []) {
  if (!node || typeof node !== 'object') return found
  if (Array.isArray(node)) node.forEach(each => nodesOf(each, found))
  else {
    found.push(node)
    nodesOf(node.children ?? [], found)
  }
  return found
}

const holdsRoute = node => buttonsIn(node, 'move:').length > 0

function withoutRoute(node) {
  if (!node || typeof node !== 'object') return node
  if (Array.isArray(node)) return node.map(withoutRoute)
  const children = node.children ?? []
  const isBesideRoute = children.length > 1 && children.some(holdsRoute)
  return { ...node, children: isBesideRoute ? children.filter(child => !holdsRoute(child)) : children.map(withoutRoute) }
}

export const topIn = tree => textIn(withoutRoute(tree))
export const movesIn = tree => buttonsIn(tree, 'move:').map(textIn).join(' ')

export const buttonsIn = (tree, prefix = '') => nodesOf(tree).filter(node => node.type === 'Button' && String(node.props?.key ?? '').startsWith(prefix))
export const labelsIn = (tree, prefix) => buttonsIn(tree, prefix).map(node => String(node.props.label))

export async function startSession({ defer, model, plugins = [PLUGIN], box = sandbox(defer), surface = 'desktop', tasks = 'todo', env = {}, allow = 'Bash,Read,Edit,Write,Grep,Glob,TodoWrite,TaskCreate,TaskUpdate,Agent,Task,Skill' }) {
  const messages = []
  const waiting = new Map()
  const permissions = []
  const debugFile = path.join(box.root, 'debug.log')
  const child = spawn(
    'claude',
    ['-p', '--input-format', 'stream-json', '--output-format', 'stream-json', '--verbose', ...plugins.flatMap(each => ['--plugin-dir', each]), '--allowedTools', allow, '--permission-prompt-tool', 'stdio', '--debug-file', debugFile],
    { cwd: box.work, env: { ...environment(box, model, tasks), ...env } },
  )
  box.owns(child.pid)
  child.once('exit', () => box.exited(child.pid))
  let pending = ''
  let errors = ''
  let serial = 0
  const exited = new Promise(resolve => {
    child.once('exit', resolve)
    child.once('error', error => {
      errors += error.message
      resolve()
    })
  })
  defer(async () => {
    if (child.exitCode === null && child.signalCode === null) await stopWindowsTree(child.pid)
    child.stdin.end()
    const timers = [setTimeout(() => child.kill('SIGTERM'), 100), setTimeout(() => child.kill('SIGKILL'), 5_000)]
    await exited
    timers.forEach(timer => clearTimeout(timer))
  })
  child.stderr.on('data', chunk => (errors += chunk))
  child.stdout.on('data', chunk => {
    const lines = (pending + chunk).split('\n')
    pending = lines.pop()
    for (const line of lines.filter(Boolean)) {
      const message = JSON.parse(line)
      messages.push(message)
      if (message.type === 'control_response') waiting.get(message.response.request_id)?.(message.response)
      if (message.type === 'control_request' && message.request.subtype === 'can_use_tool') permissions.push(message)
    }
  })
  const write = sent => child.stdin.write(`${JSON.stringify(sent)}\n`)

  async function control(request) {
    const id = `c${(serial += 1)}`
    const answered = new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error(`no answer to ${request.subtype}: ${errors}`)), WAIT_MS)
      waiting.set(id, reply => {
        clearTimeout(timer)
        resolve(reply)
      })
    })
    write({ type: 'control_request', request_id: id, request })
    const reply = await answered
    if (reply.subtype !== 'success') throw new Error(`${request.subtype}: ${reply.error}`)
    return reply.response
  }

  function checkLoaded() {
    const init = messages.find(message => message.subtype === 'init')
    if (!init) return
    const missing = plugins.filter(folder => !init.plugins.some(plugin => plugin.path === folder))
    const broken = [...session.debug().matchAll(/hooks module did not load: (.*)/g)].map(match => match[1])
    if (missing.length === 0 && broken.length === 0) return
    const reasons = [...(init.plugin_errors ?? []).map(error => error.message), ...broken]
    throw new Error(`the plugin did not load from ${(missing.length > 0 ? missing : plugins).join(', ')}: ${reasons.join('; ') || 'no plugin found in that folder'}`)
  }

  const results = () => messages.filter(message => message.type === 'result').length

  const session = {
    messages,
    permissions,
    debug: () => fs.readFileSync(debugFile, 'utf8'),
    say: text => write({ type: 'user', message: { role: 'user', content: text } }),
    async turnEnds(count = results() + 1) {
      await until(`turn ${count} to end`, () => results() >= count, WAIT_MS, 20)
    },
    async ask(text) {
      const before = results()
      session.say(text)
      await session.turnEnds(before + 1)
    },
    async render({ isWorking = false, columns = 100, component = 'AbovePrompt', rows = 24, props = {} } = {}) {
      const drawn = await control({
        subtype: 'ui_render',
        surface,
        component,
        instance_id: 'above',
        client_id: 'desk1',
        props: { ...BAND, isWorking, bodyColumns: columns, maxRows: rows, ...props },
      })
      return drawn.tree
    },
    async press(node) {
      const redraws = () => messages.filter(message => message.subtype === 'ui_invalidate').length
      const before = redraws()
      const answer = await control({ subtype: 'ui_press', plugin: node.press.plugin, handle: node.press.handle, key: node.props.key, surface })
      await until(`a redraw after pressing ${node.props.key}`, () => redraws() > before, 10_000)
      await sleep(50)
      return answer
    },
    async pressKey(prefix, index = 0, options = {}) {
      const tree = await session.render(options)
      const button = buttonsIn(tree, prefix)[index]
      if (!button) throw new Error(`no button ${prefix}[${index}] in: ${textIn(tree)}`)
      await session.press(button)
      return session.render(options)
    },
    row: async options => textIn(await session.render(options)),
    top: async options => topIn(await session.render(options)),
    reads: (row, options) => session.drawn(words => words === row, options, `the row "${row}"`),
    readsTop: (row, options) => session.drawn((_, tree) => topIn(tree) === row, options, `the top of the row "${row}"`),
    async drawn(predicate, options = {}, what = 'the drawing') {
      checkLoaded()
      let last = null
      try {
        return await until(what, async () => {
          last = await session.render(options)
          return predicate(textIn(last), last) ? last : null
        })
      } catch (error) {
        throw new Error(`${error.message}; ${textIn(last) ? `the last row was "${textIn(last)}"` : 'the row was empty'}`)
      }
    },
    respond(permission, response) {
      write({ type: 'control_response', response: { subtype: 'success', request_id: permission.request_id, response } })
    },
    async interrupt() {
      await control({ subtype: 'interrupt' })
    },
  }
  await control({ subtype: 'initialize' })
  return session
}
