import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { gate, startModel } from './model.mjs'
import { PLUGIN, cleanups, sandbox, startSession, until } from './session.mjs'

const HERE = path.dirname(fileURLToPath(import.meta.url))

export const bash = (command, description = command, extra = {}) => ({ name: 'Bash', input: { command, description, ...extra } })
export const read = file => ({ name: 'Read', input: { file_path: file } })
export const edit = (file, from, to) => ({ name: 'Edit', input: { file_path: file, old_string: from, new_string: to } })
export const write = (file, content = 'text\n') => ({ name: 'Write', input: { file_path: file, content } })
export const todos = (...steps) => ({ name: 'TodoWrite', input: { todos: steps.map(([content, status]) => ({ content, status, activeForm: content })) } })
export const agent = (description, prompt, extra = {}) => ({ name: 'Agent', input: { description, prompt, subagent_type: 'general-purpose', ...extra } })
export const ask = question => ({
  name: 'AskUserQuestion',
  input: { questions: [{ question, header: 'Pick', multiSelect: false, options: [{ label: 'Red', description: 'first' }, { label: 'Blue', description: 'second' }] }] },
})
export const calls = (...tools) => ({ tools })
export const says = say => ({ say })

export async function stage(t, options = {}) {
  const defer = cleanups(t)
  const model = await startModel(defer)
  const box = sandbox(defer)
  for (const [name, content] of Object.entries(options.files ?? {})) {
    const file = path.join(box.work, name)
    fs.mkdirSync(path.dirname(file), { recursive: true })
    fs.writeFileSync(file, content)
  }
  if (options.side) model.onSide(options.side)
  if (options.planTool || options.notesTool || options.archiveTool) {
    const servers = {
      ...(options.planTool ? { ccd_turn: { command: process.execPath, args: [path.join(HERE, 'plan-server.mjs')] } } : {}),
      ...(options.archiveTool ? { ccd_session_mgmt: { command: process.execPath, args: [path.join(HERE, 'archive-server.mjs'), options.archiveTool] } } : {}),
      ...(options.notesTool ? { team_notes: { command: process.execPath, args: [path.join(HERE, 'notes-server.mjs')] } } : {}),
    }
    fs.writeFileSync(path.join(box.work, '.mcp.json'), JSON.stringify({ mcpServers: servers }))
    fs.writeFileSync(path.join(box.home, '.claude', 'settings.json'), JSON.stringify({ enableAllProjectMcpServers: true }))
  }
  const session = await startSession({ defer, model, box, plugins: options.pluginCopy ? [options.pluginCopy(box)].flat() : (options.plugins ?? [PLUGIN]), allow: options.allow, surface: options.surface, tasks: options.tasks, env: options.env })
  const gates = []
  defer(() => gates.forEach(each => each.open()))
  const file = name => path.join(box.work, name)
  return {
    model,
    session,
    file,
    held(extra = {}) {
      const made = gate()
      gates.push(made)
      return { reply: { hold: made.wait, ...extra }, open: made.open }
    },
    async reaches(step, marker = '#go') {
      await until(`request ${step} of ${marker}`, () =>
        model.asked.some(request => (request.tools?.length ?? 0) > 1 && JSON.stringify(request.messages).includes(marker) && request.messages.filter(message => message.role === 'assistant').length >= step),
      )
    },
  }
}

const REGISTER = path.join('hooks', 'register.tsx')
export const CURRENT = fs.readFileSync(path.join(PLUGIN, REGISTER), 'utf8')

export const watched = register => ({
  env: { CLAUDE_CODE_PLUGIN_DIR_WATCH: '1' },
  pluginCopy: box => {
    const copy = path.join(box.work, 'session-strip')
    fs.cpSync(PLUGIN, copy, { recursive: true, filter: source => !/^(e2e|tests|node_modules)($|[\\/])/.test(path.relative(PLUGIN, source)) })
    fs.writeFileSync(path.join(copy, REGISTER), register)
    return copy
  },
})

export async function reload(set, content) {
  const loads = () => set.session.debug().split('hooks module session-strip@inline reloaded').length
  const before = loads()
  let writtenAt = 0
  await until('the reload', () => {
    if (loads() > before || Date.now() - writtenAt <= 3_000) return loads() > before
    writtenAt = Date.now()
    fs.writeFileSync(set.file(path.join('session-strip', REGISTER)), content)
  })
}
