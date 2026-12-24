import type { Register } from 'claude-code'

import { CALLS, EDGE_COLOR, MOD, REFUSALS_FILE, TREE_FILE } from './run'

export const register: Register = on => {
  let hasCalled = false

  on('turn.start', async ($, e, next) => {
    const started = await next(e)
    if (hasCalled || e.agentId !== undefined) return started
    hasCalled = true
    const refusals: string[] = []
    for (const call of CALLS) {
      const ran = await $.tool.call(call as never)
      if (ran.deny || ran.isError) refusals.push(`${JSON.stringify(call)}: ${ran.deny ?? ran.text}`)
    }
    await $.fs.write(REFUSALS_FILE, refusals.join('\n'))
    return started
  })

  on('ui.render', { component: 'AbovePromptList' }, async ($, e, next) => {
    const { Box } = $.ui.resolve(e)
    const band = await next(e)
    await $.fs.write(TREE_FILE, JSON.stringify(e.props.rows.find(row => row.plugin === MOD)?.tree ?? null))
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
