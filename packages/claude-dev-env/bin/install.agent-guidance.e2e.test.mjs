/**
 * Drives the installer the way a person runs it and reads the instruction file each desktop app loads.
 */

import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const PACKAGE_ROOT = dirname(dirname(fileURLToPath(import.meta.url)));
const INSTALLER_PATH = join(PACKAGE_ROOT, 'bin', 'install.mjs');
const USER_NOTE = '# My own Antigravity notes\n';

function runInstaller(homeDirectory, ...extraArguments) {
    const installerRun = spawnSync(process.execPath, [INSTALLER_PATH, ...extraArguments], {
        cwd: PACKAGE_ROOT,
        encoding: 'utf8',
        env: {
            ...process.env,
            CLAUDE_CONFIG_DIR: undefined,
            LLM_SETTINGS_PROFILES_ROOT: undefined,
            CDE_INSTALL_PSTACK: '0',
            CDE_INSTALL_DEEPSTACK: '0',
            CDE_INSTALL_PELE: '0',
            CDE_INSTALL_USAGE_WRAPUP: '0',
            CDE_INSTALL_SUBAGENT_MODELS: '0',
            CDE_INSTALL_SECURITY_GUIDANCE: '0',
            CDE_INSTALL_IBELICK_SKILLS: '0',
            CDE_INSTALL_SESSION_STRIP: '0',
            HOME: homeDirectory,
            USERPROFILE: homeDirectory,
            GIT_CONFIG_GLOBAL: join(homeDirectory, '.gitconfig'),
            CODEX_HOME: join(homeDirectory, '.codex'),
        },
    });
    assert.equal(installerRun.status, 0, installerRun.stderr);
}

test('install gives Claude, Codex, Antigravity, Gemini CLI and Grok the guidance, and uninstall takes it back out', (context) => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-agent-guidance-'));
    context.after(() => rmSync(homeDirectory, { recursive: true, force: true }));
    const antigravityGuidancePath = join(homeDirectory, '.gemini', 'AGENTS.md');
    const geminiSettingsPath = join(homeDirectory, '.gemini', 'settings.json');
    const grokGuidancePath = join(homeDirectory, '.grok', 'AGENTS.md');
    mkdirSync(dirname(antigravityGuidancePath), { recursive: true });
    mkdirSync(dirname(grokGuidancePath), { recursive: true });
    writeFileSync(antigravityGuidancePath, USER_NOTE);
    writeFileSync(geminiSettingsPath, JSON.stringify({ security: { auth: { selectedType: 'gemini-api-key' } } }, null, 2));
    writeFileSync(grokGuidancePath, USER_NOTE);

    runInstaller(homeDirectory);

    const codexGuidance = readFileSync(join(homeDirectory, '.codex', 'AGENTS.md'), 'utf8');
    const antigravityGuidance = readFileSync(antigravityGuidancePath, 'utf8');
    const grokGuidance = readFileSync(grokGuidancePath, 'utf8');
    const geminiSettings = JSON.parse(readFileSync(geminiSettingsPath, 'utf8'));
    assert.ok(antigravityGuidance.startsWith(USER_NOTE));
    assert.ok(grokGuidance.startsWith(USER_NOTE));
    assert.ok(grokGuidance.includes('## Performance principles'));
    assert.ok(grokGuidance.includes('**Cut first.**'));
    assert.ok(grokGuidance.length < 10000);
    assert.deepEqual(geminiSettings.context?.fileName, ['GEMINI.md', 'AGENTS.md']);
    assert.equal(geminiSettings.security?.auth?.selectedType, 'gemini-api-key');
    assert.ok(existsSync(join(homeDirectory, '.claude', 'rules', 'attended-sessions.md')));
    for (const eachGuidance of [codexGuidance, antigravityGuidance]) {
        const [sharedRules, attendedRules] = eachGuidance.split('## Rules for attended sessions');
        assert.ok(sharedRules.includes('**Research mode**'));
        assert.ok(sharedRules.includes('## Performance principles'));
        assert.ok(attendedRules.includes('# Correction lens'));
        assert.ok(attendedRules.includes('request-scope.md'));
        assert.ok(eachGuidance.includes('Present questions clearly'));
        assert.ok(!sharedRules.includes('# Correction lens'));
    }

    runInstaller(homeDirectory, '--update');
    assert.equal(readFileSync(antigravityGuidancePath, 'utf8'), antigravityGuidance);
    assert.equal(readFileSync(grokGuidancePath, 'utf8'), grokGuidance);
    assert.deepEqual(JSON.parse(readFileSync(geminiSettingsPath, 'utf8')).context?.fileName, ['GEMINI.md', 'AGENTS.md']);

    runInstaller(homeDirectory, '--uninstall');
    assert.equal(readFileSync(antigravityGuidancePath, 'utf8').trim(), USER_NOTE.trim());
    assert.equal(readFileSync(grokGuidancePath, 'utf8').trim(), USER_NOTE.trim());
    const uninstalledGeminiSettings = JSON.parse(readFileSync(geminiSettingsPath, 'utf8'));
    assert.equal(uninstalledGeminiSettings.context, undefined);
    assert.equal(uninstalledGeminiSettings.security?.auth?.selectedType, 'gemini-api-key');
    assert.equal(existsSync(join(homeDirectory, '.codex', 'AGENTS.md')), false);
});
