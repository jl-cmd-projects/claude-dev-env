import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { createInterface } from 'node:readline';
import { hostCommandInvocation } from './install-pstack-plugin.mjs';

const pluginName = 'claude-dev-env';
const sessionTimeoutMs = 120_000;

async function withCodex(run) {
    const { file, args, windowsVerbatimArguments } = hostCommandInvocation('codex', ['app-server']);
    const server = spawn(file, args, { windowsVerbatimArguments, stdio: ['pipe', 'pipe', 'ignore'] });
    const lines = createInterface({ input: server.stdout })[Symbol.asyncIterator]();
    let id = 0;
    let activeMethod = 'initialize';
    const stop = () => {
        server.stdin.destroy();
        server.stdout.destroy();
        server.kill('SIGKILL');
    };
    server.stdin.on('error', stop);
    function send(message) {
        server.stdin.write(JSON.stringify(message) + '\n');
    }
    async function request(method, params) {
        activeMethod = method;
        send({ method, params, id: ++id });
        for (;;) {
            const { value, done } = await lines.next();
            if (done) throw new Error(`Codex closed during ${method}`);
            let response;
            try {
                response = JSON.parse(value);
            } catch {
                throw new Error(`Invalid Codex response during ${method}`);
            }
            if (response.id !== id) continue;
            if (response.error) {
                const status = /status (\d{3})\b/.exec(response.error.message)?.[1];
                const reason = status ? `HTTP ${status}` : `RPC ${response.error.code}`;
                throw new Error(`Codex ${method} failed (${reason}). Check your ChatGPT login and plugin access.`);
            }
            return response.result;
        }
    }
    let timer;
    async function start() {
        await once(server, 'spawn');
        await request('initialize', {
            clientInfo: { name: pluginName, version: '1' },
            capabilities: { experimentalApi: true },
        });
        send({ method: 'initialized' });
        return run(request);
    }
    try {
        const timeout = new Promise((_, reject) => {
            timer = setTimeout(() => reject(new Error(`Codex timed out during ${activeMethod}`)), sessionTimeoutMs);
        });
        return await Promise.race([start(), timeout]);
    } finally {
        clearTimeout(timer);
        stop();
    }
}

async function findOwnedPlugin(request) {
    const { data } = await request('plugin/share/list', {});
    const matches = data.map(item => item.plugin).filter(plugin => plugin.name === pluginName);
    if (matches.length > 1) throw new Error('Multiple owned claude-dev-env plugins found.');
    const plugin = matches[0];
    if (plugin && (!plugin.remotePluginId || plugin.shareContext?.discoverability !== 'PRIVATE')) {
        throw new Error('Expected a private claude-dev-env plugin with a remote ID.');
    }
    return plugin;
}

export async function installCloudPlugin(pluginPath, skillNames) {
    async function checkContents(request, selector) {
        const { plugin } = await request('plugin/read', selector);
        const { summary, skills } = plugin;
        if (summary.remotePluginId !== selector.pluginName || summary.name !== pluginName) {
            throw new Error('Codex returned a different plugin.');
        }
        const enabled = new Set(skills.filter(skill => skill.enabled).map(skill => skill.name));
        const missing = skillNames.filter(name => !enabled.has(name) && !enabled.has(`${pluginName}:${name}`));
        if (missing.length) throw new Error(`Missing or disabled cloud skills: ${missing.join(', ')}`);
        for (const name of ['cleanup', 'target-sweep']) {
            const skillName = enabled.has(name) ? name : `${pluginName}:${name}`;
            const { contents } = await request('plugin/skill/read', {
                remoteMarketplaceName: selector.remoteMarketplaceName,
                remotePluginId: selector.pluginName,
                skillName,
            });
            const expected = await readFile(join(pluginPath, 'skills', name, 'SKILL.md'), 'utf8');
            if (contents !== expected) throw new Error(`Cloud skill differs from package: ${skillName}`);
        }
        return summary;
    }
    const selector = await withCodex(async request => {
        const existing = await findOwnedPlugin(request);
        let plugin = existing;
        if (!plugin) {
            const saved = await request('plugin/share/save', { pluginPath, discoverability: 'PRIVATE' });
            plugin = await findOwnedPlugin(request);
            if (!plugin || plugin.remotePluginId !== saved.remotePluginId) {
                throw new Error('Codex did not list the newly created private plugin.');
            }
        }
        const [, remoteMarketplaceName] = plugin.id.split('@');
        if (!remoteMarketplaceName) throw new Error('Codex omitted the remote marketplace.');
        const target = { remoteMarketplaceName, pluginName: plugin.remotePluginId };
        if (!plugin.installed) {
            if (existing) await checkContents(request, target);
            await request('plugin/install', target);
        }
        return target;
    });
    return withCodex(async request => {
        const summary = await checkContents(request, selector);
        if (!summary.installed || !summary.enabled) throw new Error('Cloud plugin is absent or disabled.');
        return summary.remotePluginId;
    });
}
