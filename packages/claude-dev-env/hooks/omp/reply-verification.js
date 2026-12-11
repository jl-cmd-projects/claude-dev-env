import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { fileURLToPath } from 'node:url';

export default function replyVerification(omp) {
    const gate = fileURLToPath(new URL('../blocking/final_reply_gate.py', import.meta.url));
    const python = process.platform === 'win32' ? 'python' : 'python3';
    const checkedText = new Map();
    let draft;
    omp.registerAssistantTextRenderer(({ message, contentIndex, text, streaming }) => {
        if (streaming) return '';
        return checkedText.get(message.timestamp)?.get(contentIndex) === text ? text : '';
    });
    omp.on('before_agent_start', () => {
        draft = undefined;
    });
    omp.on('assistant_message', ({ message }) => {
        draft = message.stopReason === 'stop' ? message : undefined;
    });
    omp.on('session_stop', (_event, context) => {
        if (!draft) return;
        const { timestamp, content } = draft;
        const textBlocks = new Map(content.flatMap((block, index) =>
            block.type === 'text' ? [[index, block.text]] : []));
        const text = [...textBlocks.values()].join('\n');
        if (!text.trim()) return;
        const checked = spawnSync(python, [gate], {
            encoding: 'utf8',
            input: JSON.stringify({ last_assistant_message: text, cwd: context.cwd }),
            timeout: 35000,
            windowsHide: true,
        });
        if (checked.status === 0) {
            checkedText.set(timestamp, textBlocks);
            draft = undefined;
            omp.appendEntry('reply-verification', { sha256: createHash('sha256').update(text).digest('hex') });
            context.ui.rerenderMessage(timestamp);
            return;
        }
        if (checked.status === 2 && checked.stderr.trim()) {
            return { decision: 'block', reason: checked.stderr.trim() };
        }
        const error = checked.error?.message ?? `exit ${checked.status ?? checked.signal}`;
        return { decision: 'block', reason: `The reply verification hook could not run: ${error}. Report this blocker without claiming verification.` };
    });
}
