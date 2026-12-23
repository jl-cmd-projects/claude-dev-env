import { createServer } from 'node:http';

const SUMMARY_REQUEST = /CRITICAL: Respond with TEXT ONLY|detailed summary/;

/** The server-sent events for one assistant text reply. */
export function replyEvents(text, model) {
    const usage = { input_tokens: 1, cache_creation_input_tokens: 0, cache_read_input_tokens: 0, output_tokens: 1 };
    const message = { id: 'msg_stub', type: 'message', role: 'assistant', model, content: [], stop_reason: null, stop_sequence: null, usage };
    return [
        { type: 'message_start', message },
        { type: 'content_block_start', index: 0, content_block: { type: 'text', text: '' } },
        { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text } },
        { type: 'content_block_stop', index: 0 },
        { type: 'message_delta', delta: { stop_reason: 'end_turn', stop_sequence: null }, usage: { output_tokens: 1 } },
        { type: 'message_stop' },
    ];
}

/** The text the stand-in answers: a summary for a compaction request, `ok` for any other. */
export function replyText(body) {
    return SUMMARY_REQUEST.test(JSON.stringify(body.messages.at(-1))) ? '<summary>Summary of the work.</summary>' : 'ok';
}

/** Starts a local stand-in for the Claude API on a free port. `requests` holds each message request it received. */
export async function startStubClaudeApi() {
    const requests = [];
    const server = createServer(async (request, response) => {
        const chunks = [];
        for await (const chunk of request) chunks.push(chunk);
        const isMessage = request.method === 'POST' && new URL(request.url, 'http://stub').pathname === '/v1/messages';
        const body = isMessage ? JSON.parse(Buffer.concat(chunks).toString('utf8')) : undefined;
        if (!body?.stream) {
            response.writeHead(200, { 'content-type': 'application/json' }).end(JSON.stringify({ input_tokens: 1, data: [] }));
            return;
        }
        requests.push(body);
        response.writeHead(200, { 'content-type': 'text/event-stream' });
        for (const event of replyEvents(replyText(body), body.model)) response.write(`event: ${event.type}\ndata: ${JSON.stringify(event)}\n\n`);
        response.end();
    });
    await new Promise(ready => server.listen(0, '127.0.0.1', ready));
    return { requests, url: `http://127.0.0.1:${server.address().port}`, close: () => new Promise(done => server.close(done)) };
}
