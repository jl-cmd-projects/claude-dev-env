const scriptSafe = value => JSON.stringify(value).replace(/</g, '\\u003c');

const PANEL_STYLE = `
#talk{max-width:1360px;margin-inline:auto;width:100%;padding:0 var(--gutter) var(--s6);display:grid;grid-template-columns:minmax(0,1fr);gap:var(--s3)}
#talklog{list-style:none;padding:0;display:grid;gap:var(--s2);max-height:46vh;overflow:auto}
#talklog:empty,#talknote:empty{display:none}
#talklog li{max-width:none;border-radius:var(--round);padding:var(--s2) var(--s3);background:var(--idle-wash);white-space:pre-wrap;overflow-wrap:anywhere}
#talklog li.you{background:var(--accent-wash)}
#talklog .who{display:block;font-weight:600;font-size:16px}
#talk form{display:grid;gap:var(--s2)}
#talk textarea{min-height:88px;resize:vertical}
#talk button{justify-self:start}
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
      who.textContent = (ROLE_NAMES[message.role] ?? message.role) + (message.role === 'peer' && message.from ? ' (' + message.from + ')' : '') + (message.at ? ', ' + new Date(message.at).toLocaleTimeString() : '');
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

export const messagePanel = id => `<style>${PANEL_STYLE}</style><section id="talk"><h2>Talk to this agent</h2><p id="talknote"></p><ol id="talklog"></ol><form id="talk-form"><textarea id="talktext" maxlength="4000" placeholder="Write a message" aria-label="Message to this agent"></textarea><button class="primary" id="talksend" type="submit">Send</button><div id="talkstate" role="status"></div></form></section><script>${PANEL_SCRIPT(id)}</script>`;
