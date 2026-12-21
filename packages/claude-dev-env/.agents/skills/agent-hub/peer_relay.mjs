import { spawn } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { setTimeout as delay } from 'node:timers/promises';
import { HUB_NOTICE } from './session_messages.mjs';

export const RELAY_NAME = 'hub-relay';
const REMOTE_KIND_ENVIRONMENTS = { cloud: 'anthropic_cloud', 'Remote Control': 'remote_control' };
const PEER_ROW_PATTERN = /^ +(.+) \[([0-9a-f]{6})\]  ·  (interactive|background|cloud|Remote Control|subagent|teammate)  ·  ([a-z][a-z-]*)/;
const FINISHED_STATES = new Set(['done', 'completed', 'failed', 'stopped']);
const RELAY_TIMEOUT_MS = 150_000;
const RELAY_POLL_MS = 2000;
const RELAY_REMOVE_WAIT_MS = 2000;
const RELAY_REMOVE_ATTEMPTS = 4;
const LIST_PROMPT = 'Call the ListAgents tool once. Reply with the tool result exactly as returned and nothing else.';

const claudeCommand = () => {
  const override = process.env.AGENT_HUB_CLAUDE;
  return override?.startsWith('[') ? JSON.parse(override) : ['claude'];
};

export function parsePeers(text) {
  return String(text).split('\n').flatMap(line => {
    const match = PEER_ROW_PATTERN.exec(line);
    return match ? [{ title: match[1], short_id: match[2], kind: match[3], state: match[4] }] : [];
  });
}

export function peerSessions(all_peers, now_iso) {
  return all_peers.filter(each => REMOTE_KIND_ENVIRONMENTS[each.kind]).map(each => ({
    id: `peer-${each.short_id}`,
    title: each.title,
    environment_kind: REMOTE_KIND_ENVIRONMENTS[each.kind],
    session_status: each.state === 'busy' ? 'SESSION_STATUS_RUNNING' : 'SESSION_STATUS_IDLE',
    status_bucket: each.state === 'busy' ? 'SESSION_STATUS_BUCKET_WORKING' : 'SESSION_STATUS_BUCKET_REVIEW_READY',
    updated_at: now_iso,
    peer_state: each.state,
  }));
}

export function lastAssistantText(transcript_path) {
  let text = '';
  for (const line of readFileSync(transcript_path, 'utf8').split('\n')) {
    let record = null;
    try { record = JSON.parse(line); } catch { continue; }
    if (record?.type !== 'assistant' || !Array.isArray(record.message?.content)) continue;
    const joined = record.message.content.filter(each => each.type === 'text').map(each => each.text).join('\n');
    if (joined) text = joined;
  }
  return text;
}

function runClaude(all_args, cwd) {
  const [command, ...all_prefix] = claudeCommand();
  return new Promise((resolve, reject) => {
    const child = spawn(command, [...all_prefix, ...all_args], { cwd, windowsHide: true });
    let standard_text = '';
    let error_text = '';
    child.stdout.on('data', chunk => { standard_text += chunk; });
    child.stderr.on('data', chunk => { error_text += chunk; });
    child.on('error', reject);
    child.on('close', code => resolve({ code, standard_text, error_text }));
  });
}

export async function relayTurn(prompt, tools, { cwd, findTranscript }) {
  const started = await runClaude(['--bg', '--remote-control', RELAY_NAME, '--name', RELAY_NAME, '--model', 'claude-opus-5-6', '--effort', 'low', '--allowedTools', tools, '--', prompt], cwd);
  const id = started.standard_text.match(/backgrounded · (\w+)/)?.[1];
  if (!id) throw new Error(`${started.standard_text}\n${started.error_text}`.trim().split('\n')[0] || 'The relay session did not start.');
  try {
    const deadline = Date.now() + RELAY_TIMEOUT_MS;
    for (;;) {
      const listing = await runClaude(['agents', '--json', '--all'], cwd);
      const entry = JSON.parse(listing.standard_text).find(each => each.id === id);
      if (entry && FINISHED_STATES.has(entry.state)) {
        const transcript_path = findTranscript(entry.sessionId);
        if (!transcript_path) throw new Error('The relay session wrote no transcript in a folder the hub reads.');
        const reply = lastAssistantText(transcript_path);
        if (!reply) throw new Error('The relay session ended without a reply.');
        return reply;
      }
      if (Date.now() > deadline) throw new Error('The relay session took too long.');
      await delay(RELAY_POLL_MS);
    }
  } finally {
    await runClaude(['stop', id], cwd).catch(() => {});
    for (let attempt = 0; attempt < RELAY_REMOVE_ATTEMPTS; attempt += 1) {
      await delay(RELAY_REMOVE_WAIT_MS);
      const removal = await runClaude(['rm', id], cwd).catch(() => null);
      if (removal?.standard_text.startsWith('removed')) break;
    }
  }
}

export const NUDGE_TEXT = 'Nudge from the agent hub: your status on the agent hub is out of date. Update your agent status record (current task, tasks done, progress, time left) and your task list, then answer here in one short line saying what you updated.';

const SENT_PATTERN = /^sent:/i;

const sendPrompt = (target, text) => [
  `Use the SendMessage tool exactly once to send the message between the markers to the session ${target}.`,
  'Call ListAgents first only when you need the address. When no session or more than one session fits, send nothing.',
  'When the SendMessage tool reports the message was sent, reply "Sent:" followed by the tool result. For any other outcome, including a tool error, reply "Not sent:" followed by the reason.',
  '<message>',
  text,
  '</message>',
].join('\n');

export const peerTarget = session => session.id.startsWith('peer-') ? `listed as [${session.id.slice('peer-'.length)}]` : `titled ${JSON.stringify(session.title)}`;

export async function sendMessage(session, text, options) {
  const tool_reply = (await relayTurn(sendPrompt(peerTarget(session), `${text}\n\n${HUB_NOTICE}`), 'ListAgents,SendMessage', options)).trim();
  return { delivered: SENT_PATTERN.test(tool_reply), result: tool_reply.slice(0, 500) };
}

export async function listPeers(options) {
  const all_peers = parsePeers(await relayTurn(LIST_PROMPT, 'ListAgents', options));
  if (!all_peers.length) throw new Error('Claude Code returned no session rows, so the saved list stays as it was.');
  return all_peers;
}
