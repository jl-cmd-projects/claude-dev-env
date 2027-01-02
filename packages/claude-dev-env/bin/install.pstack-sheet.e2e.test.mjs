/**
 * Drives the installer the way a person runs it and reads the pstack model sheet a Claude home holds.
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

function writeSucceedingHostCommand(directory, name) {
    mkdirSync(directory, { recursive: true });
    const isWindows = process.platform === 'win32';
    const commandPath = join(directory, isWindows ? `${name}.cmd` : name);
    writeFileSync(commandPath, isWindows ? '@echo off\r\n' : '#!/bin/sh\n', { mode: 0o755 });
    return commandPath;
}

function emptyHome(context) {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-pstack-sheet-'));
    context.after(() => rmSync(homeDirectory, { recursive: true, force: true }));
    const claudeHome = join(homeDirectory, '.claude');
    const commandDirectory = join(homeDirectory, 'host-commands');
    const environment = {
        ...process.env,
        LLM_SETTINGS_PROFILES_ROOT: undefined,
        HOME: homeDirectory,
        USERPROFILE: homeDirectory,
        CODEX_HOME: join(homeDirectory, '.codex'),
        CLAUDE_CONFIG_DIR: claudeHome,
        GIT_CONFIG_GLOBAL: join(homeDirectory, '.gitconfig'),
        CDE_CLAUDE_EXECUTABLE: writeSucceedingHostCommand(commandDirectory, 'claude'),
        CDE_CODEX_EXECUTABLE: writeSucceedingHostCommand(commandDirectory, 'codex'),
        CDE_INSTALL_PSTACK: '1',
        CDE_INSTALL_DEEPSTACK: '0',
        CDE_INSTALL_PELE: '0',
        CDE_INSTALL_USAGE_WRAPUP: '0',
        CDE_INSTALL_SUBAGENT_MODELS: '0',
        CDE_INSTALL_SECURITY_GUIDANCE: '0',
        CDE_INSTALL_IBELICK_SKILLS: '0',
        CDE_INSTALL_SESSION_STRIP: '0',
        CDE_INSTALL_STANDING_RULES: '0',
    };
    return {
        homeDirectory,
        claudeHome,
        sheetPath: join(claudeHome, 'pstack-models.md'),
        runInstaller: () => spawnSync(process.execPath, [INSTALLER_PATH], {
            cwd: PACKAGE_ROOT,
            encoding: 'utf8',
            env: environment,
        }),
    };
}

test('install into an empty home seeds the pstack sheet, and a second install keeps the user sheet', (context) => {
    const home = emptyHome(context);

    const firstRun = home.runInstaller();

    assert.equal(firstRun.status, 0, firstRun.stderr);
    assert.match(readFileSync(home.sheetPath, 'utf8'), /^feature, refactoring: sonnet @medium$/m);
    const hubLines = readFileSync(join(home.claudeHome, 'CLAUDE.md'), 'utf8').split('\n');
    assert.deepEqual(hubLines.slice(-3), ['', '@pstack-models.md', '']);
    const manifest = JSON.parse(readFileSync(join(home.claudeHome, '.claude-dev-env-manifest.json'), 'utf8'));
    assert.equal(manifest.files.includes(home.sheetPath), false);

    writeFileSync(home.sheetPath, 'bug-fix: haiku\n');
    const secondRun = home.runInstaller();

    assert.equal(secondRun.status, 0, secondRun.stderr);
    assert.equal(readFileSync(home.sheetPath, 'utf8'), 'bug-fix: haiku\n');
});

test('a failed install removes the pstack sheet it created', (context) => {
    const home = emptyHome(context);
    mkdirSync(join(home.homeDirectory, '.codex', 'codex-sol.md'), { recursive: true });

    const failedRun = home.runInstaller();

    assert.notEqual(failedRun.status, 0, failedRun.stdout);
    assert.match(failedRun.stdout, /\(pstack model sheet\)/);
    assert.match(failedRun.stderr, /prior installation restored/);
    assert.equal(existsSync(home.sheetPath), false);
});
