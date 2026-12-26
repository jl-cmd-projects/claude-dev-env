#!/usr/bin/env node

import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';

const SCRIPT_DIR = dirname(fileURLToPath(import.meta.url));
const PACKAGE_DIR = resolve(SCRIPT_DIR, '../../../..');
const REPO_ROOT = resolve(PACKAGE_DIR, '../..');
const PLUGIN_MANIFEST = join(PACKAGE_DIR, '.claude-plugin', 'plugin.json');
const DESKTOP_SCENARIO = join(PACKAGE_DIR, 'e2e', 'desktop-app.json');
const FAST_CHECK_DIR = join(PACKAGE_DIR, 'node_modules', 'fast-check');
const DESKTOP_TOOLS = ['claude', 'convert', 'curl', 'dbus-run-session', 'dpkg-deb', 'import', 'openbox', 'Xvfb', 'xdotool'];

function commandVersion(command, args) {
    const ran = spawnSync(command, args, { encoding: 'utf8' });
    if (ran.error || ran.status !== 0) return null;
    return `${ran.stdout ?? ''}${ran.stderr ?? ''}`.trim().split(/\r?\n/)[0] || 'ok';
}

function collectDoctor() {
    const nodeMajor = Number.parseInt(process.versions.node.split('.')[0], 10);
    const claudeVersion = commandVersion('claude', ['--version']);
    const manifest = existsSync(PLUGIN_MANIFEST) ? JSON.parse(readFileSync(PLUGIN_MANIFEST, 'utf8')) : null;
    const scenario = existsSync(DESKTOP_SCENARIO) ? JSON.parse(readFileSync(DESKTOP_SCENARIO, 'utf8')) : null;
    const isLinuxX64 = process.platform === 'linux' && process.arch === 'x64';
    const missingWindowTools = isLinuxX64
        ? DESKTOP_TOOLS.filter(tool => spawnSync('which', [tool]).status !== 0)
        : ['64-bit Linux required'];
    const canCaptureWindow = isLinuxX64 && missingWindowTools.length === 0;
    const isReady = nodeMajor >= 22 && Boolean(claudeVersion) && Boolean(manifest?.version) && Boolean(scenario);
    return {
        isReady,
        platform: process.platform,
        arch: process.arch,
        node: process.versions.node,
        claude: claudeVersion,
        pluginVersion: manifest?.version ?? null,
        hasScenario: Boolean(scenario),
        scenarioFields: scenario && !Array.isArray(scenario) ? Object.keys(scenario) : Array.isArray(scenario) ? ['calls'] : [],
        hasFastCheck: existsSync(FAST_CHECK_DIR),
        canCaptureWindow,
        missingWindowTools,
    };
}

function printDoctor(report) {
    console.log(`Node.js: ${report.node}`);
    console.log(`Claude CLI: ${report.claude ?? 'missing'}`);
    console.log(`Plugin version: ${report.pluginVersion ?? 'missing'}`);
    console.log(`Scenario fields: ${report.hasScenario ? report.scenarioFields.join(', ') : 'missing'}`);
    console.log(`Property test dep (fast-check): ${report.hasFastCheck ? 'installed' : 'absent (run npm install in packages/session-strip)'}`);
    console.log(`Window capture: ${report.canCaptureWindow ? 'available locally' : `delegated to Ubuntu CI (${report.missingWindowTools.join(', ')})`}`);
    console.log(`Doctor command: ${report.isReady ? 'ready' : 'not ready'}`);
}

function stepsFor(feature) {
    const validate = {
        id: 'validate',
        command: 'claude',
        args: ['plugin', 'validate', PACKAGE_DIR],
        cwd: REPO_ROOT,
        shell: false,
    };
    const inventory = {
        id: 'inventory',
        command: process.execPath,
        args: ['--experimental-strip-types', '--test', join(PACKAGE_DIR, 'tests', 'inventory.test.mjs')],
        cwd: REPO_ROOT,
        shell: false,
    };
    const plugin = {
        id: 'plugin-tests',
        command: 'claude',
        args: ['plugin', 'test', PACKAGE_DIR],
        cwd: REPO_ROOT,
        shell: false,
    };
    const e2e = (id, file, pattern) => ({
        id,
        command: process.execPath,
        args: [
            '--experimental-strip-types',
            '--test',
            ...(pattern ? [`--test-name-pattern=${pattern}`] : []),
            join(PACKAGE_DIR, 'e2e', file),
        ],
        cwd: REPO_ROOT,
        shell: false,
    });
    const map = {
        validate: [validate],
        inventory: [inventory],
        plugin: [validate, plugin],
        status: [
            validate,
            inventory,
            e2e('e2e-status', 'states.e2e.mjs', 'before any work it reads ready|a running turn reads working|pressing Stuck opens the failing action'),
        ],
        moves: [
            validate,
            e2e('e2e-moves', 'moves.e2e.mjs', 'three moves show the current one and the goal|the line under working says what the current step is on desktop'),
        ],
        press: [
            validate,
            e2e('e2e-press', 'moves.e2e.mjs', 'every move opens and closes at every width and the row keeps its words on desktop'),
        ],
        secrets: [
            validate,
            e2e('e2e-secrets', 'secrets.e2e.mjs', 'a password in a step and in the closing message reaches neither the row nor the small model'),
        ],
        all: [
            validate,
            inventory,
            plugin,
            e2e('e2e-status', 'states.e2e.mjs', 'before any work it reads ready|a running turn reads working'),
            e2e('e2e-moves', 'moves.e2e.mjs', 'three moves show the current one and the goal'),
            e2e('e2e-press', 'moves.e2e.mjs', 'every move opens and closes at every width and the row keeps its words on desktop'),
            e2e('e2e-secrets', 'secrets.e2e.mjs', 'a password in a step and in the closing message reaches neither the row nor the small model'),
        ],
    };
    return map[feature] ?? null;
}

function runFeature(feature, outDir) {
    const steps = stepsFor(feature);
    if (!steps) {
        console.error(`Unknown feature "${feature}". Use one of: status, moves, press, secrets, validate, inventory, plugin, all.`);
        return 2;
    }
    const doctor = collectDoctor();
    if (!doctor.isReady) {
        printDoctor(doctor);
        return 1;
    }
    const evidenceDir = outDir ? resolve(outDir) : mkdtempSync(join(tmpdir(), 'session-strip-proof-'));
    const scratchDir = mkdtempSync(join(tmpdir(), 'session-strip-scratch-'));
    mkdirSync(evidenceDir, { recursive: true });
    writeFileSync(join(evidenceDir, 'doctor.json'), JSON.stringify(doctor, null, 2));
    const results = [];
    try {
        for (const step of steps) {
            const started = Date.now();
            const ran = spawnSync(step.command, step.args, {
                cwd: step.cwd,
                encoding: 'utf8',
                shell: step.shell,
                maxBuffer: 1 << 26,
            });
            const durationMs = Date.now() - started;
            const logFile = join(evidenceDir, `${step.id}.log`);
            const combined = [
                `COMMAND: ${step.command} ${step.args.join(' ')}`,
                `EXIT: ${ran.status}`,
                `DURATION_MS: ${durationMs}`,
                '--- STDOUT ---',
                ran.stdout ?? '',
                '--- STDERR ---',
                ran.stderr ?? '',
            ].join('\n');
            writeFileSync(logFile, combined);
            const isPassed = !ran.error && ran.status === 0;
            results.push({ id: step.id, passed: isPassed, exitCode: ran.status, durationMs, logFile });
            console.log(`${isPassed ? 'PASS' : 'FAIL'} ${step.id} (${durationMs}ms) -> ${logFile}`);
        }
    } finally {
        rmSync(scratchDir, { recursive: true, force: true });
    }
    const isAllPassed = results.every(item => item.passed);
    const summary = {
        feature,
        passed: isAllPassed,
        evidenceDir,
        scratchCleaned: !existsSync(scratchDir),
        windowProofHost: doctor.canCaptureWindow ? 'local' : 'ubuntu-ci-required',
        steps: results,
    };
    writeFileSync(join(evidenceDir, 'summary.json'), JSON.stringify(summary, null, 2));
    console.log(`Evidence: ${evidenceDir}`);
    console.log(`Summary: ${results.filter(item => item.passed).length}/${results.length} steps passed`);
    return isAllPassed ? 0 : 1;
}

const { positionals: [command], values } = parseArgs({
    allowPositionals: true,
    options: {
        feature: { type: 'string', default: 'status' },
        out: { type: 'string' },
    },
});

if (command === 'doctor') {
    const report = collectDoctor();
    printDoctor(report);
    process.exitCode = report.isReady ? 0 : 1;
} else if (command === 'run') {
    process.exitCode = runFeature(values.feature, values.out);
} else {
    console.error('Usage: verify-session-strip.mjs <doctor | run [--feature <status|moves|press|secrets|validate|inventory|plugin|all>] [--out <folder>]>');
    process.exitCode = 2;
}
