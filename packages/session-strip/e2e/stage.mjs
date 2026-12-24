import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { gate, startModel } from './model.mjs'
import { photographTree } from './render.mjs'
import { PLUGIN, buttonsIn, cleanups, sandbox, startSession, textIn, until } from './session.mjs'

const HERE = path.dirname(fileURLToPath(import.meta.url))

export const labels = over => ({ text: JSON.stringify({ adds: '', moves: [], steps: [], learned: '', group: '', isNewGroup: false, ...over }) })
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
    async photograph(name, shot = {}) {
      return photographTree(name, await session.render(shot), shot.columns ?? 100)
    },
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

export async function fold(session, options = {}) {
  const [close] = buttonsIn(await session.render(options), 'all-steps')
  if (close) await session.press(close)
}

export async function stepsShown(session, options = {}) {
  await fold(session, options)
  const count = buttonsIn(await session.render(options), 'move:').length
  const seen = []
  for (let index = 0; index < count; index += 1) {
    const tree = await session.pressKey('move:', index, options)
    seen.push(...buttonsIn(tree, 'step:').map(button => (button.children?.length ? textIn(button) : String(button.props.label))))
    await fold(session, options)
  }
  return seen
}
