import { execFile } from 'node:child_process'
import fs from 'node:fs'
import { setTimeout as sleep } from 'node:timers/promises'
import { promisify } from 'node:util'

const STOP_MS = 10_000

export const signal = (pid, name) => {
  try {
    return process.kill(pid, name)
  } catch {
    return false
  }
}

const startedIn = root => pid => {
  try {
    return fs.readFileSync(`/proc/${pid}/environ`, 'utf8').includes(root)
  } catch {
    return false
  }
}

export async function stopWindowsTree(pid) {
  if (process.platform !== 'win32') return
  await promisify(execFile)('taskkill', ['/PID', String(pid), '/T', '/F'], { windowsHide: true }).catch(() => {})
}

export async function stopLeftovers(root) {
  if (process.platform !== 'linux') return
  const left = () => fs.readdirSync('/proc').filter(name => /^\d+$/.test(name)).map(Number).filter(startedIn(root))
  const end = Date.now() + STOP_MS
  for (let pids = left(); pids.length > 0; pids = left()) {
    if (Date.now() > end) throw new Error(`still running in ${root}: ${pids.join(', ')}`)
    pids.forEach(pid => signal(pid, 'SIGKILL'))
    await sleep(20)
  }
}
