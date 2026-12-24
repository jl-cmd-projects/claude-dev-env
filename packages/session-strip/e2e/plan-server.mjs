import { createInterface } from 'node:readline'

const TOOL = {
  name: 'update_plan',
  description: 'Set or advance the task list',
  inputSchema: {
    type: 'object',
    properties: { items: { type: 'array' }, advance: { type: 'boolean' }, done: { type: 'array' }, start: { type: 'number' } },
  },
  annotations: { readOnlyHint: true },
}

const RESULTS = {
  initialize: request => ({ protocolVersion: request.params.protocolVersion, capabilities: { tools: {} }, serverInfo: { name: 'ccd_turn', version: '1.0.0' } }),
  'tools/list': () => ({ tools: [TOOL] }),
  'tools/call': request => {
    const isRefusing = !Array.isArray(request.params.arguments.items ?? [])
    return { isError: isRefusing, content: [{ type: 'text', text: isRefusing ? 'items must be a list' : 'Plan updated' }] }
  },
}

createInterface({ input: process.stdin }).on('line', line => {
  if (!line.trim()) return
  const request = JSON.parse(line)
  if (request.id === undefined) return
  process.stdout.write(`${JSON.stringify({ jsonrpc: '2.0', id: request.id, result: RESULTS[request.method]?.(request) ?? {} })}\n`)
})
