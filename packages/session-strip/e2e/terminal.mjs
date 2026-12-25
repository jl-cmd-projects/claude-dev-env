import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'

import { PLUGIN, TEST_KEY, environment, sandbox, sleep, until } from './session.mjs'

export const hasTmux = () => {
  try {
    execFileSync('tmux', ['-V'])
    return true
  } catch {
    return false
  }
}

const quoted = text => `'${text.replace(/'/g, `'\\''`)}'`

export async function startTerminal({ defer, model, plugins = [PLUGIN], box = sandbox(defer), columns = 120, rows = 45, allow = 'Bash,Read,Edit,Write,TodoWrite', tasks }) {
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
  const tmux = (...command) => execFileSync('tmux', ['-S', path.join(box.root, 'tmux'), ...command], { stdio: 'pipe' }).toString()
  const copies = plugins.map((folder, index) => {
    const copy = path.join(box.root, `plugin-${index}`)
    fs.cpSync(folder, copy, { recursive: true, filter: source => path.basename(source) !== 'node_modules' })
    return copy
  })
  const variables = Object.entries(environment(box, model, tasks)).map(([name, held]) => `${name}=${quoted(held)}`)
  const command = ['exec', 'env', '-i', 'TERM=xterm-256color', 'COLORTERM=truecolor', ...variables, 'claude', '--permission-mode', 'default', ...copies.flatMap(each => ['--plugin-dir', quoted(each)]), '--allowedTools', quoted(allow)]
  const pid = Number(tmux('new-session', '-d', '-P', '-F', '#{pane_pid}', '-s', 'main', '-x', String(columns), '-y', String(rows), '-c', box.work, command.join(' ')))
  box.owns(pid)
  const signal = name => {
    try {
      return process.kill(pid, name)
    } catch {
      return false
    }
  }
  let alive = true
  const noticeExit = () => {
    if (!alive || signal(0)) return
    alive = false
    box.exited(pid)
  }
  const watch = setInterval(noticeExit, 50)
  watch.unref()
  defer(async () => {
    clearInterval(watch)
    noticeExit()
    if (!alive) return
    signal('SIGTERM')
    await until('claude to exit', () => !signal(0), 5_000).catch(() => signal('SIGKILL'))
    await until('the terminal to exit', () => !signal(0))
    noticeExit()
  })

  const screen = () => tmux('capture-pane', '-p', '-t', 'main')

  const terminal = {
    screen,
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
    press: (...keys) => tmux('send-keys', '-t', 'main', ...keys),
    async click(text, { from = 0, last = false } = {}) {
      const words = new RegExp(text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
      const place = async () => {
        await terminal.shows(words)
        const lines = screen().split('\n')
        const found = lines.map((line, row) => ({ line, row, column: line.indexOf(text, from) })).filter(each => each.column >= 0)
        return last ? found.at(-1) : found[0]
      }
      let at = await place()
      for (let tries = 0, before; tries < 20 && !(at && before && before.row === at.row && before.column === at.column); tries += 1) {
        before = at
        await sleep(200)
        at = await place()
      }
      const column = [...at.line.slice(0, at.column)].length + 1
      tmux('send-keys', '-t', 'main', '-l', `\u001b[<0;${column};${at.row + 1}M\u001b[<0;${column};${at.row + 1}m`)
      await sleep(600)
    },
    resize: width => tmux('resize-window', '-t', 'main', '-x', String(width)),
  }
  await terminal.shows(/❯/)
  await sleep(800)
  return terminal
}
