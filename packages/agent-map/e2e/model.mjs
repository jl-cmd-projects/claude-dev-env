import http from 'node:http'

const USAGE = { input_tokens: 1, output_tokens: 1 }
const DONE = { say: 'All finished now.' }

export const gate = () => {
  let open
  const wait = new Promise(resolve => (open = resolve))
  return { wait, open }
}

const textOf = message =>
  typeof message.content === 'string' ? message.content : message.content.map(block => (block.type === 'text' ? block.text : '')).join('\n')

function placeIn(messages, markers) {
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    if (messages[index].role !== 'user') continue
    const said = textOf(messages[index])
    const marker = markers.find(each => said.includes(each))
    if (marker) return { marker, step: messages.slice(index).filter(message => message.role === 'assistant').length }
  }
  return null
}

export async function startModel() {
  const scripts = new Map()
  const asked = []
  let serial = 0
  let side = () => ({ text: '{}' })

  const contentOf = reply => [
    ...(reply.say ? [{ type: 'text', text: reply.say }] : []),
    ...(reply.tools ?? []).map(tool => ({ type: 'tool_use', id: tool.id ?? `toolu_${(serial += 1)}`, name: tool.name, input: tool.input })),
  ]

  const message = (model, content, stop) => ({ id: `msg_${(serial += 1)}`, type: 'message', role: 'assistant', model, content, stop_reason: stop, stop_sequence: null, usage: USAGE })

  function stream(response, model, content, stop) {
    const events = [['message_start', { message: message(model, [], null) }]]
    content.forEach((block, index) => {
      const isText = block.type === 'text'
      const opened = isText ? { type: 'text', text: '' } : { type: 'tool_use', id: block.id, name: block.name, input: {} }
      const delta = isText ? { type: 'text_delta', text: block.text } : { type: 'input_json_delta', partial_json: JSON.stringify(block.input) }
      events.push(['content_block_start', { index, content_block: opened }], ['content_block_delta', { index, delta }], ['content_block_stop', { index }])
    })
    events.push(['message_delta', { delta: { stop_reason: stop, stop_sequence: null }, usage: USAGE }], ['message_stop', {}])
    response.writeHead(200, { 'content-type': 'text/event-stream' })
    for (const [type, fields] of events) response.write(`event: ${type}\ndata: ${JSON.stringify({ type, ...fields })}\n\n`)
    response.end()
  }

  async function answer(request, response) {
    const wantsTools = (request.tools?.length ?? 0) > 1
    const place = wantsTools ? placeIn(request.messages, [...scripts.keys()]) : null
    const reply = wantsTools ? ((place && scripts.get(place.marker)[place.step]) ?? DONE) : await side(request)
    if (reply.hold) await reply.hold
    if (reply.status) {
      response.writeHead(reply.status, { 'content-type': 'application/json', 'x-should-retry': 'false' })
      return response.end(JSON.stringify({ type: 'error', error: { type: 'api_error', message: 'scripted failure' } }))
    }
    const isForced = !wantsTools && request.tool_choice?.type === 'tool'
    const content = isForced
      ? [{ type: 'tool_use', id: `toolu_${(serial += 1)}`, name: request.tool_choice.name, input: reply.input ?? {} }]
      : wantsTools ? contentOf(reply) : [{ type: 'text', text: reply.text ?? '' }]
    const stop = content.some(block => block.type === 'tool_use') ? 'tool_use' : 'end_turn'
    if (request.stream) return stream(response, request.model, content, stop)
    response.writeHead(200, { 'content-type': 'application/json' })
    response.end(JSON.stringify(message(request.model, content, stop)))
  }

  const server = http.createServer((incoming, response) => {
    let body = ''
    incoming.on('data', chunk => (body += chunk))
    incoming.on('end', () => {
      if (!incoming.url.startsWith('/v1/messages') || incoming.url.includes('count_tokens')) {
        response.writeHead(200, { 'content-type': 'application/json' })
        return response.end('{"input_tokens":1}')
      }
      const request = JSON.parse(body)
      asked.push(request)
      answer(request, response).catch(() => response.destroy())
    })
  })
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve))

  return {
    url: `http://127.0.0.1:${server.address().port}`,
    asked,
    script: (marker, replies) => scripts.set(marker, replies),
    onSide: handler => (side = handler),
    close: () => {
      server.closeAllConnections()
      server.close()
    },
  }
}
