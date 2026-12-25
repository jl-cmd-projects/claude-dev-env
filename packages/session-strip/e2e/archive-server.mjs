import { createInterface } from 'node:readline'

const isRefusing = process.argv[2] === 'refuses'
const LONG_ANSWER = process.argv[2] === 'rambles' ? Array.from({ length: 200 }, (_, line) => `Reason ${line + 1}`).join('\n') : ''

const RESULTS = {
  initialize: request => ({ protocolVersion: request.params.protocolVersion, capabilities: { tools: {} }, serverInfo: { name: 'ccd_session_mgmt', version: '1.0.0' } }),
  'tools/list': () => ({ tools: [{ name: 'archive_session', description: 'Archive a session', inputSchema: { type: 'object' } }] }),
  'tools/call': request => ({
    isError: isRefusing,
    content: [{ type: 'text', text: isRefusing ? 'This session is pinned' : LONG_ANSWER || `Archived ${request.params.arguments.session_id}` }],
  }),
}

createInterface({ input: process.stdin }).on('line', line => {
  if (!line.trim()) return
  const request = JSON.parse(line)
  if (request.id === undefined) return
  process.stdout.write(`${JSON.stringify({ jsonrpc: '2.0', id: request.id, result: RESULTS[request.method]?.(request) ?? {} })}\n`)
})
