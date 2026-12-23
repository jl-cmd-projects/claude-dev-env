import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { gate, startModel } from './model.mjs'
import { photographTree } from './render.mjs'
import { AGENT_MAP, buttonsIn, sandbox, startSession, textIn, until } from './session.mjs'

export const PLAN_SERVER = path.join(path.dirname(fileURLToPath(import.meta.url)), 'plan-server.mjs')

export const NOTES_SERVER = path.join(path.dirname(fileURLToPath(import.meta.url)), 'notes-server.mjs')

export const labels = over => ({ text: JSON.stringify({ adds: '', moves: [], now: '', steps: [], learned: '', group: '', isNewGroup: false, ...over }) })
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
  const model = await startModel()
  const box = sandbox()
  for (const [name, content] of Object.entries(options.files ?? {})) {
    const file = path.join(box.work, name)
    fs.mkdirSync(path.dirname(file), { recursive: true })
    fs.writeFileSync(file, content)
  }
  if (options.side) model.onSide(options.side)
  if (options.planTool || options.notesTool) {
    const servers = {
      ...(options.planTool ? { ccd_turn: { command: process.execPath, args: [PLAN_SERVER] } } : {}),
      ...(options.notesTool ? { team_notes: { command: process.execPath, args: [NOTES_SERVER] } } : {}),
    }
    fs.writeFileSync(path.join(box.work, '.mcp.json'), JSON.stringify({ mcpServers: servers }))
    fs.writeFileSync(path.join(box.home, '.claude', 'settings.json'), JSON.stringify({ enableAllProjectMcpServers: true }))
  }
  const session = await startSession({ model, box, plugins: options.pluginCopy ? [options.pluginCopy(box)] : (options.plugins ?? [AGENT_MAP]), ...(options.allow ? { allow: options.allow } : {}), ...(options.surface ? { surface: options.surface } : {}), ...(options.tasks ? { tasks: options.tasks } : {}), ...(options.env ? { env: options.env } : {}) })
  const gates = []
  t.after(async () => {
    gates.forEach(each => each.open())
    await session.close()
    model.close()
  })
  const file = name => path.join(box.work, name)
  return {
    model,
    session,
    file,
    gate() {
      const made = gate()
      gates.push(made)
      return made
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
    async photograph(name, options = {}) {
      return photographTree(name, await session.render(options), options.columns ?? 100)
    },
  }
}

export async function fold(session, options = {}) {
  const [close] = buttonsIn(await session.render(options), 'all-steps')
  if (close) await session.press(close)
}

export async function acrossMoves(session, read, options = {}) {
  await fold(session, options)
  const count = buttonsIn(await session.render(options), 'move:').length
  const seen = []
  for (let index = 0; index < count; index += 1) {
    seen.push(...(await read(await session.pressKey('move:', index, options))))
    await fold(session, options)
  }
  return seen
}

export const stepsShown = (session, options = {}) => acrossMoves(session, tree => buttonsIn(tree, 'step:').map(textIn), options)
