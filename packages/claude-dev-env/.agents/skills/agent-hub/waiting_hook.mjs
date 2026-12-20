#!/usr/bin/env node
import { mkdirSync, writeFileSync, renameSync } from 'node:fs';
import { join } from 'node:path';
import { homedir } from 'node:os';

const SESSION_ID_PATTERN = /^[A-Za-z0-9_.-]{1,128}$/;
const PERMISSION_TYPE = 'permission_prompt';

export function waitingRecord(event, now_ms) {
  if (event === null || typeof event !== 'object' || event.hook_event_name !== 'Notification') return null;
  if (typeof event.session_id !== 'string' || !SESSION_ID_PATTERN.test(event.session_id)) return null;
  const message = typeof event.message === 'string' ? event.message : '';
  const is_permission = event.notification_type === PERMISSION_TYPE || (event.notification_type === undefined && /permission/i.test(message));
  if (!is_permission) return null;
  return { id: event.session_id, record: { message, at_ms: now_ms } };
}

export function writeWaiting(event, hub_dir, now_ms = Date.now()) {
  const found = waitingRecord(event, now_ms);
  if (!found) return null;
  const waiting_dir = join(hub_dir, 'waiting');
  mkdirSync(waiting_dir, { recursive: true });
  const path = join(waiting_dir, `${found.id}.json`);
  writeFileSync(`${path}.tmp`, JSON.stringify(found.record));
  renameSync(`${path}.tmp`, path);
  return path;
}

if (process.argv[1]?.endsWith('waiting_hook.mjs')) {
  const all_chunks = [];
  process.stdin.on('data', chunk => all_chunks.push(chunk));
  process.stdin.on('end', () => {
    try {
      writeWaiting(JSON.parse(Buffer.concat(all_chunks).toString('utf8')), process.env.AGENT_HUB_DIR || join(homedir(), '.agent-hub'));
    } catch (error) {
      process.stderr.write(`agent hub waiting hook: ${error.message}\n`);
    }
    process.exit(0);
  });
}
