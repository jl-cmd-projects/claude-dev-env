const scriptSafe = value => JSON.stringify(value).replace(/</g, '\\u003c');

const PANEL_STYLE = `
#talk h2{font-size:18px;margin:0 0 6px}
#talk .note{color:var(--mut);font-size:14px;margin:0 0 10px}
#talklog{list-style:none;margin:0 0 12px;padding:0;display:grid;gap:8px;max-height:46vh;overflow:auto}
#talklog li{display:block;border-radius:10px;padding:8px 12px;background:var(--track);white-space:pre-wrap;overflow-wrap:anywhere;font-size:15px}
#talklog li.you{border-left:4px solid var(--live)}
#talklog li.assistant{border-left:4px solid var(--done)}
#talklog li.peer{border-left:4px solid var(--warn)}
#talklog .who{display:block;color:var(--mut);font-size:12px;margin-bottom:2px}
#talk form{display:grid;gap:8px}
#talk textarea{font:inherit;color:var(--ink);background:var(--bg);border:1px solid var(--line);border-radius:10px;padding:10px;min-height:72px;resize:vertical;width:100%;box-sizing:border-box}
#talk button{font:inherit;justify-self:start;padding:8px 18px;border-radius:999px;border:0;background:var(--live);color:#fff;cursor:pointer}
#talk button:disabled{opacity:.55;cursor:wait}
#talkstate{color:var(--mut);font-size:14px;min-height:1.2em}
`;

const PANEL_SCRIPT = id => `(() => {
const id = ${scriptSafe(id)};
const log = document.getElementById('talklog');
const note = document.getElementById('talknote');
const state = document.getElementById('talkstate');
const button = document.getElementById('talksend');
const field = document.getElementById('talktext');
const ROLE_NAMES = { you: 'You, through the hub', assistant: 'This agent', peer: 'Another session', user: 'Typed in the session' };
const REMOTE_NOTES = {
  anthropic_cloud: 'This is a cloud session. It takes your message, but Claude Code does not let a cloud session answer by message. Read its reply in claude.ai/code.',
  remote_control: 'This session runs on another machine with Remote Control. It takes your message, and an offline one gets it when its machine reconnects. Claude Code does not return its reply here, so read it in claude.ai/code.'
};
let last = '';
const draftKey = 'agent-hub-draft-' + id;
try { field.value = sessionStorage.getItem(draftKey) ?? ''; } catch (error) {}
field.oninput = () => { try { sessionStorage.setItem(draftKey, field.value); } catch (error) {} };
async function load() {
  try {
    const reply = await fetch('/api/agent/' + encodeURIComponent(id) + '/messages');
    const body = await reply.json();
    note.textContent = REMOTE_NOTES[body.environment_kind] ?? '';
    const signature = JSON.stringify(body.messages);
    if (signature === last) return;
    last = signature;
    log.replaceChildren(...body.messages.map(message => {
      const item = document.createElement('li');
      item.className = message.role;
      const who = document.createElement('span');
      who.className = 'who';
      who.textContent = (ROLE_NAMES[message.role] ?? message.role) + (message.role === 'peer' && message.from ? ' (' + message.from + ')' : '') + (message.at ? ' · ' + new Date(message.at).toLocaleTimeString() : '');
      item.append(who, message.text);
      return item;
    }));
    log.scrollTop = log.scrollHeight;
  } catch (error) {
    state.textContent = 'Could not read the conversation.';
  }
}
document.getElementById('talk-form').onsubmit = async event => {
  event.preventDefault();
  const text = field.value.trim();
  if (!text) return;
  button.disabled = true;
  window.agentHubSending = true;
  state.textContent = 'Sending through Claude Code. This takes up to a minute.';
  try {
    const reply = await fetch('/api/message', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ id, text }) });
    const body = await reply.json();
    if (reply.ok && body.delivered) { field.value = ''; field.oninput(); state.textContent = 'Sent.'; }
    else state.textContent = body.error ?? body.result ?? 'Not sent.';
  } catch (error) {
    state.textContent = 'Not sent.';
  }
  button.disabled = false;
  window.agentHubSending = false;
  load();
};
load();
setInterval(load, 3000);
})();`;

export const messagePanel = id => `<style>${PANEL_STYLE}</style><main><section class="panel" id="talk"><h2>Talk to this agent</h2><p class="note" id="talknote"></p><ol id="talklog"></ol><form id="talk-form"><textarea id="talktext" maxlength="4000" placeholder="Write a message" aria-label="Message to this agent"></textarea><button id="talksend" type="submit">Send</button><div id="talkstate" role="status"></div></form></section></main><script>${PANEL_SCRIPT(id)}</script>`;
