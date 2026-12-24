import fs from 'node:fs'
import { createInterface } from 'node:readline'
import { setTimeout as sleep } from 'node:timers/promises'

const GRACE_MS = 5_000
const root = process.argv[2]

const signal = (pid, name) => {
  try {
    return process.kill(pid, name)
  } catch {
    return false
  }
}

const pids = new Set()
for await (const line of createInterface({ input: process.stdin })) {
  const [word, pid] = line.split(' ')
  if (word === 'exited') pids.delete(Number(pid))
  else pids.add(Number(pid))
}

await Promise.all(
  [...pids].map(async pid => {
    let alive = signal(pid, 'SIGTERM')
    const end = Date.now() + GRACE_MS
    while (alive && Date.now() < end) {
      await sleep(50)
      alive = signal(pid, 0)
    }
    if (alive) signal(pid, 'SIGKILL')
  }),
)
fs.rmSync(root, { recursive: true, force: true, maxRetries: 20, retryDelay: 100 })
