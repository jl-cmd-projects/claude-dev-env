import type { EngineInterface, Register } from 'claude-code'

import { ABORT_AFTER_CALLS, CALLS, EDGE_COLOR, MOD, REFUSALS_FILE, TREE_FILE } from './run'

let published = Promise.resolve()

/** Swaps each file in whole and in order, so that the driver never reads half of one. */
function publish($: EngineInterface, file: string, text: string) {
  const write = async () => {
    await $.fs.write(`${file}.partial`, text)
    await $.fs.rename(`${file}.partial`, file)
  }
  published = published.then(write, write)
  return published
}

export const register: Register = on => {
  let hasCalled = false

  on('turn.start', async ($, e, next) => {
    const started = await next(e)
    if (hasCalled || e.agentId !== undefined) return started
    hasCalled = true
    const refusals: string[] = []
    for (const call of CALLS) {
      const { expectError, ...input } = call as Record<string, unknown>
      const ran = await $.tool.call(input as never)
      if (ran.deny || (ran.isError && !expectError)) refusals.push(`${JSON.stringify(call)}: ${ran.deny ?? ran.text}`)
    }
    await publish($, REFUSALS_FILE, refusals.join('\n'))
    if (ABORT_AFTER_CALLS) await $.turn.abort({ turnId: e.turnId }).catch(() => undefined)
    return started
  })

  on('ui.render', { component: 'AbovePromptList' }, async ($, e, next) => {
    const { Box } = $.ui.resolve(e)
    const band = await next(e)
    await publish($, TREE_FILE, JSON.stringify(e.props.rows.find(row => row.plugin === MOD)?.tree ?? null))
    const edge = () => <Box width="100%" height={0.3} backgroundColor={EDGE_COLOR} />
    return (
      <Box flexDirection="column">
        {edge()}
        {band}
        {edge()}
      </Box>
    )
  })
}
