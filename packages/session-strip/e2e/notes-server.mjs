import { createInterface } from 'node:readline'

const RESULTS = {
  initialize: request => ({ protocolVersion: request.params.protocolVersion, capabilities: { tools: {} }, serverInfo: { name: 'team_notes', version: '1.0.0' } }),
  'tools/list': () => ({ tools: [{ name: 'look_up', description: 'Look up a note', inputSchema: { type: 'object' }, annotations: { readOnlyHint: true } }] }),
  'tools/call': () => ({ content: [{ type: 'text', text: 'No note found' }] }),
}

createInterface({ input: process.stdin }).on('line', line => {
  if (!line.trim()) return
  const request = JSON.parse(line)
  if (request.id === undefined) return
  process.stdout.write(`${JSON.stringify({ jsonrpc: '2.0', id: request.id, result: RESULTS[request.method]?.(request) ?? {} })}\n`)
})
