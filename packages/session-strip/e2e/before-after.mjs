import path from 'node:path'

import { PLUGIN, textIn } from './session.mjs'
import { bash, calls, says, stage } from './stage.mjs'

const folder = path.resolve(process.argv[2] ?? PLUGIN)
const cleanups = []
const context = { after: cleanup => cleanups.push(cleanup) }

try {
  const set = await stage(context, { plugins: [folder], allow: 'Bash' })
  set.model.script('#go', [calls(bash('sleep 60', 'Run the full tests', { run_in_background: true })), says('Started.')])
  await set.session.ask('rebuild checkout #go')
  console.log(textIn(await set.session.drawn(words => words.includes('⏳'), {}, 'a row with the waiting mark ⏳')))
} finally {
  for (const cleanup of cleanups) await cleanup()
}
