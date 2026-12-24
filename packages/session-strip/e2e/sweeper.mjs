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

const pids = []
for await (const line of createInterface({ input: process.stdin })) pids.push(Number(line))

await Promise.all(
  pids.map(async pid => {
    signal(pid, 'SIGTERM')
    const end = Date.now() + GRACE_MS
    while (signal(pid, 0) && Date.now() < end) await sleep(50)
    signal(pid, 'SIGKILL')
  }),
)
fs.rmSync(root, { recursive: true, force: true, maxRetries: 20, retryDelay: 100 })
