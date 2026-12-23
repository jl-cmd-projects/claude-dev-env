import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'

import { AGENT_MAP, TEST_KEY, environment, sandbox, sleep, until } from './session.mjs'

export const hasTmux = () => {
  try {
    execFileSync('tmux', ['-V'])
    return true
  } catch {
    return false
  }
}

const quoted = text => `'${text.replace(/'/g, `'\\''`)}'`
let serial = 0

export async function startTerminal({ model, plugins = [AGENT_MAP], box = sandbox(), columns = 120, rows = 45, allow = 'Bash,Read,Edit,Write,TodoWrite' }) {
  const config = path.join(box.home, '.claude', '.claude.json')
  fs.writeFileSync(
    config,
    JSON.stringify({
      hasCompletedOnboarding: true,
      theme: 'dark',
      customApiKeyResponses: { approved: [TEST_KEY.slice(-20)], rejected: [] },
      projects: { [fs.realpathSync(box.work)]: { hasTrustDialogAccepted: true } },
    }),
  )
  const socket = `agent-map-${process.pid}-${(serial += 1)}`
  const tmux = (...command) => execFileSync('tmux', ['-L', socket, ...command]).toString()
  const variables = Object.entries(environment(box, model)).map(([name, held]) => `${name}=${quoted(held)}`)
  const command = ['env', '-i', 'TERM=xterm-256color', 'COLORTERM=truecolor', ...variables, 'claude', '--permission-mode', 'default', ...plugins.flatMap(each => ['--plugin-dir', quoted(each)]), '--allowedTools', quoted(allow)]
  tmux('new-session', '-d', '-s', 'main', '-x', String(columns), '-y', String(rows), '-c', box.work, command.join(' '))

  const screen = () => tmux('capture-pane', '-p', '-t', 'main')

  const terminal = {
    box,
    screen,
    colored: () => tmux('capture-pane', '-p', '-e', '-t', 'main'),
    size: { columns, rows },
    async shows(pattern, timeout) {
      try {
        return await until(`${pattern} on screen`, async () => (pattern.test(screen()) ? screen() : null), timeout)
      } catch (error) {
        throw new Error(`${error.message}\n${screen()}`)
      }
    },
    async gone(pattern) {
      return until(`${pattern} to leave the screen`, async () => (pattern.test(screen()) ? null : screen()))
    },
    async type(text) {
      tmux('send-keys', '-t', 'main', '-l', text)
      await sleep(250)
      tmux('send-keys', '-t', 'main', 'Enter')
    },
    key: name => tmux('send-keys', '-t', 'main', name),
    async click(text, { from = 0, last = false } = {}) {
      await terminal.shows(new RegExp(text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')))
      const lines = screen().split('\n')
      const found = lines.map((line, row) => ({ row, column: line.indexOf(text, from) })).filter(each => each.column >= 0)
      const at = last ? found.at(-1) : found[0]
      const column = [...lines[at.row].slice(0, at.column)].length + 1
      tmux('send-keys', '-t', 'main', '-l', `\u001b[<0;${column};${at.row + 1}M\u001b[<0;${column};${at.row + 1}m`)
      await sleep(600)
    },
    resize: width => tmux('resize-window', '-t', 'main', '-x', String(width)),
    async close() {
      try {
        tmux('kill-server')
      } finally {
        await until('the folder to be removed', async () => {
          try {
            box.remove()
            return true
          } catch {
            return null
          }
        })
      }
    },
  }
  await terminal.shows(/❯/)
  await sleep(800)
  return terminal
}
