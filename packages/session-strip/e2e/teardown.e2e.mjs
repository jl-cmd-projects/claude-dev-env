import assert from 'node:assert/strict'
import fs from 'node:fs'
import { test } from 'node:test'

import { until } from './session.mjs'
import { bash, calls, says, stage } from './stage.mjs'

const isRunning = pid => fs.existsSync(`/proc/${pid}/exe`)

test('teardown stops a detached background command', { skip: process.platform !== 'linux' }, async t => {
  const closers = []
  const close = async () => {
    for (const each of closers.splice(0)) await each()
  }
  t.after(close)
  const set = await stage({ after: each => closers.push(each) }, { allow: 'Bash' })
  const command = '(setsid sleep 60 & echo $! > started); sleep 60'
  set.model.script('#go', [calls(bash(command, 'Run the slow build', { run_in_background: true })), says('Started.')])
  await set.session.ask('rebuild checkout #go')
  const pid = Number(await until('the detached command to start', () => fs.existsSync(set.file('started')) && fs.readFileSync(set.file('started'), 'utf8').trim()))
  assert.ok(isRunning(pid))

  await close()

  assert.equal(isRunning(pid), false)
})
