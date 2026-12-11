const withheld = 'Reply withheld. The verification check needs attention.';

export function register(on) {
    on('turn.step', async function* ($, event, next) {
        if (event.agentId) return yield* next(event);
        const source = next(event);
        const chunks = [];
        let step = await source.next();
        while (!step.done) {
            chunks.push(step.value);
            step = await source.next();
        }
        const result = step.value;
        const text = chunks.filter(chunk => chunk.kind === 'text').map(chunk => chunk.text).join('');
        let accepted = !text.trim();
        if (!accepted) {
            try {
                const gate = await $.env.get('CDE_REPLY_GATE');
                const python = await $.env.get('CDE_REPLY_PYTHON');
                if (gate && python) {
                    const checked = await $.process.run([python, gate], {
                        stdin: JSON.stringify({ last_assistant_message: text }),
                        timeoutMs: 37000,
                    });
                    accepted = checked.exitCode === 0;
                }
            } catch {
                accepted = false;
            }
        }
        if (accepted) {
            yield* chunks;
            return result;
        }
        let replacement = withheld;
        for (const chunk of chunks) {
            if (chunk.kind !== 'text') yield chunk;
            else if (replacement) {
                yield { ...chunk, text: replacement };
                replacement = '';
            }
        }
        return { ...result, answer: withheld };
    });
}
