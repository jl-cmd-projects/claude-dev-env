import { createServer } from 'node:http';

const SUMMARY_REQUEST = /CRITICAL: Respond with TEXT ONLY|detailed summary/;

/** A prompt that starts with these words makes the stand-in call `ToolSearch` with the rest of it. */
export const SEARCH_PROMPT = 'Search for a tool: ';

/** Whether Claude Code sent this request to summarize the conversation. */
export const isSummaryRequest = body => SUMMARY_REQUEST.test(JSON.stringify(body.messages.at(-1)));

/** The stand-in's answer: a summary for a compaction, a `ToolSearch` call for a search prompt, `ok` for any other request. */
export function replyFor(body) {
    if (isSummaryRequest(body)) return { text: '<summary>Summary of the work.</summary>' };
    const prompt = body.messages.filter(({ role }) => role === 'user').at(-1).content;
    const texts = typeof prompt === 'string' ? [prompt] : prompt.map(({ text }) => text ?? '');
    const search = texts.find(text => text.startsWith(SEARCH_PROMPT));
    return search ? { query: search.slice(SEARCH_PROMPT.length) } : { text: 'ok' };
}

/** The server-sent events for one assistant reply. */
export function replyEvents({ text, query }, model) {
    const usage = { input_tokens: 1, cache_creation_input_tokens: 0, cache_read_input_tokens: 0, output_tokens: 1 };
    const message = { id: 'msg_stub', type: 'message', role: 'assistant', model, content: [], stop_reason: null, stop_sequence: null, usage };
    const [block, delta, stopReason] = query === undefined
        ? [{ type: 'text', text: '' }, { type: 'text_delta', text }, 'end_turn']
        : [{ type: 'tool_use', id: 'toolu_search', name: 'ToolSearch', input: {} }, { type: 'input_json_delta', partial_json: JSON.stringify({ query, max_results: 5 }) }, 'tool_use'];
    return [
        { type: 'message_start', message },
        { type: 'content_block_start', index: 0, content_block: block },
        { type: 'content_block_delta', index: 0, delta },
        { type: 'content_block_stop', index: 0 },
        { type: 'message_delta', delta: { stop_reason: stopReason, stop_sequence: null }, usage: { output_tokens: 1 } },
        { type: 'message_stop' },
    ];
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
        for (const event of replyEvents(replyFor(body), body.model)) response.write(`event: ${event.type}\ndata: ${JSON.stringify(event)}\n\n`);
        response.end();
    });
    await new Promise(ready => server.listen(0, '127.0.0.1', ready));
    return { requests, url: `http://127.0.0.1:${server.address().port}`, close: () => new Promise(done => server.close(done)) };
}
