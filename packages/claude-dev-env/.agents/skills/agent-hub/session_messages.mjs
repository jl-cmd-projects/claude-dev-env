import { readFileSync, statSync, openSync, readSync, closeSync } from 'node:fs';

export const HUB_NOTICE = '(Sent from the agent hub. Answer in your own session and do not send a message back.)';
const TAIL_BYTES = 1_048_576;
const MESSAGE_LIMIT = 20;
const TEXT_LIMIT = 2000;

function readTail(path) {
  const size = statSync(path).size;
  if (size <= TAIL_BYTES) return readFileSync(path, 'utf8');
  const handle = openSync(path, 'r');
  try {
    const buffer = Buffer.alloc(TAIL_BYTES);
    readSync(handle, buffer, 0, TAIL_BYTES, size - TAIL_BYTES);
    const text = buffer.toString('utf8');
    return text.slice(text.indexOf('\n') + 1);
  } finally { closeSync(handle); }
}

function textOf(content) {
  if (typeof content === 'string') return content;
  if (!Array.isArray(content)) return '';
  return content.filter(each => each?.type === 'text').map(each => each.text).join('\n');
}

function messageFor(record, relay_name) {
  const text = textOf(record.message?.content).trim();
  if (record.type === 'assistant') return text ? { role: 'assistant', text } : null;
  if (record.type !== 'user') return null;
  if (record.origin?.kind === 'peer') {
    const sent_by_hub = record.origin.name === relay_name;
    const body = String(record.origin.body ?? '');
    return { role: sent_by_hub ? 'you' : 'peer', from: record.origin.name ?? null, text: sent_by_hub ? body.replace(`\n\n${HUB_NOTICE}`, '') : body };
  }
  return text && !text.startsWith('<') ? { role: 'user', text } : null;
}

export function conversation(transcript_path, relay_name) {
  const all_messages = [];
  for (const line of readTail(transcript_path).split('\n')) {
    let record = null;
    try { record = JSON.parse(line); } catch { continue; }
    const message = record && messageFor(record, relay_name);
    if (message?.text) all_messages.push({ ...message, text: message.text.slice(0, TEXT_LIMIT), at: record.timestamp ?? null });
  }
  return all_messages.slice(-MESSAGE_LIMIT);
}
