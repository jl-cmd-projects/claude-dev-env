# Feed the hub

## Sessions on this machine

The hub reads the start and end of each transcript changed in the last 3 days, at most 256 KB from each. A session is working while its last turn is mid-tool and the file changed in the last 10 minutes. It needs you while its last turn holds an unanswered `AskUserQuestion` or `ExitPlanMode`. Otherwise it is stopped, and after 12 hours quiet it moves to Archived. The title is the session's own title, else its first prompt.

A transcript does not show an open permission prompt. Add this hook to `~/.claude/settings.json` so the hub lists that session under needs you until the prompt is answered:

```json
{ "hooks": { "Notification": [ { "matcher": "permission_prompt", "hooks": [ { "type": "command", "command": "node <path>/agent-hub/waiting_hook.mjs" } ] } ] } }
```

The hook writes `<hub dir>/waiting/<session id>.json`. Set `AGENT_HUB_DIR` when the hub runs with `--dir`. The record counts while the session's last turn waits on a tool and nothing was written to the transcript after the record.

## Status pushes

Agents feed the hub themselves. Each `status_update.mjs` step can also post the new status to the hub, so the page changes the moment an agent writes, with no collector and no polling:

```bash
export AGENT_HUB_URL=http://my-pc:7878 AGENT_HUB_ID=$SESSION_ID AGENT_HUB_TOKEN=<token>
node ../agent-status-page/status_update.mjs --state run.json start build
```

The page listens on `/api/events` and redraws on every change. Each row whose id is a session id links to `https://claude.ai/code/<id>`, beside any `links` the status carries. The session list is optional: post it to add sessions that keep no status.


| Route | Body | Effect |
| --- | --- | --- |
| `POST /api/sessions` | The `list_sessions` result, or `{ "sessions": [...] }` | Sets the session list to the posted one |
| `POST /api/status/<session id>` | One `agent-status/1` object | Saves it after the status core's checks; a failing status gets `422` with each problem |
| `GET /api/board` | | The raw sessions and statuses |
| `GET /api/events` | | Server-sent events: one snapshot on connect and one after each change |

A session's bucket comes from `status_bucket`. A session that is not running and carries `post_turn_summary.needs_action` goes to "needs you"; a running session's question is from an earlier turn, so it is ignored. A status record's bucket comes from the status core's verdict. When both exist, the status record decides, because the agent writes it from its own task list. The session still decides when it waits on the person or failed, and when it is archived while its status is done or stopped. A status with a blocked task and no running task stays under needs you after its heartbeat lapses, because a waiting agent writes nothing more.

