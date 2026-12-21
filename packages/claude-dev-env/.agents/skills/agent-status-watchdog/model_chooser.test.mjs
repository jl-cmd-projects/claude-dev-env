import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';

import fc from 'fast-check';

import {
    ALL_HOSTS, ANTIGRAVITY_NOTE, DUET_NOTE, HELIUM_IN_APP, LADDER, detectHost, directArguments, gatherFacts, isOnPath, nextAttempt, planAttempts,
} from './model_chooser.mjs';

const runs = { numRuns: Number(process.env.WATCHDOG_PROPERTY_RUNS ?? 400) };
const ladderIndex = step_id => LADDER.findIndex(step => step.id === step_id);

const factsArbitrary = fc.record({
    host: fc.constantFrom(...ALL_HOSTS),
    commands: fc.record({ claude: fc.boolean(), codex: fc.boolean(), python: fc.boolean() }),
    accounts: fc.record({ claude: fc.integer({ min: 0, max: 6 }), codex: fc.integer({ min: 0, max: 6 }) }),
    broker_path: fc.option(fc.constant('/tools/account_broker.py'), { nil: null }),
    report_directory: fc.constant('/tmp/watchdog-reports'),
});
const HOST_MODEL_HOSTS = ['duet', 'antigravity'];
const nonDuetFactsArbitrary = factsArbitrary.filter(facts => !HOST_MODEL_HOSTS.includes(facts.host));

test('attempts keep the ladder order: Haiku, then Luna, then Helium', () => {
    fc.assert(fc.property(factsArbitrary, facts => {
        const all_positions = planAttempts(facts).attempts.map(attempt => ladderIndex(attempt.step_id));
        assert.deepEqual(all_positions, [...all_positions].sort((left, right) => left - right));
    }), runs);
});

test('every ladder step is either planned or skipped with a reason, exactly once', () => {
    fc.assert(fc.property(factsArbitrary, facts => {
        const plan = planAttempts(facts);
        const all_seen = [...plan.attempts.map(attempt => attempt.step_id), ...plan.skipped.map(skip => skip.step_id)];
        assert.deepEqual([...all_seen].sort(), LADDER.map(step => step.id).sort());
        for (const skip of plan.skipped) assert.ok(skip.reason.length > 0);
    }), runs);
});

test('a step is planned exactly when its command is installed and its model is known', () => {
    fc.assert(fc.property(nonDuetFactsArbitrary, facts => {
        const all_planned = new Set(planAttempts(facts).attempts.map(attempt => attempt.step_id));
        for (const step of LADDER) {
            const is_runnable = step.unknown === null && facts.commands[step.product];
            assert.equal(all_planned.has(step.id), is_runnable, step.id);
        }
    }), runs);
});

test('the account broker wraps a step exactly when there is a broker, Python and more than one account', () => {
    fc.assert(fc.property(nonDuetFactsArbitrary, facts => {
        for (const attempt of planAttempts(facts).attempts) {
            const should_broker = Boolean(facts.broker_path) && facts.commands.python && facts.accounts[attempt.product] > 1;
            assert.equal(attempt.is_brokered, should_broker);
            const direct = directArguments(LADDER[ladderIndex(attempt.step_id)]);
            assert.deepEqual(attempt.argv.slice(-direct.length), direct);
            if (should_broker) assert.deepEqual(attempt.argv.slice(2, 5), ['run', '--product', attempt.product]);
            else assert.deepEqual(attempt.argv, direct);
        }
    }), runs);
});

test('Claude Duet and Antigravity desktop plan no command and use the model picked in the app', () => {
    const hostArbitrary = fc.constantFrom(...HOST_MODEL_HOSTS);
    fc.assert(fc.property(factsArbitrary, hostArbitrary, (facts, host) => {
        const plan = planAttempts({ ...facts, host });
        assert.equal(plan.uses_host_model, true);
        assert.deepEqual(plan.attempts, []);
        assert.deepEqual(plan.notes, [host === 'duet' ? DUET_NOTE : ANTIGRAVITY_NOTE]);
    }), runs);
});

test('outside Antigravity desktop, Helium is skipped because no command starts it', () => {
    fc.assert(fc.property(nonDuetFactsArbitrary, facts => {
        const plan = planAttempts(facts);
        assert.ok(plan.skipped.some(skip => skip.step_id === 'helium-low' && skip.reason === HELIUM_IN_APP));
        assert.deepEqual(plan.notes, []);
    }), runs);
});

test('the next attempt is the first one not yet tried, and nothing follows a success', () => {
    const outcomeArbitrary = fc.constantFrom('ok', 'usage_limit', 'unavailable', 'failed');
    fc.assert(fc.property(nonDuetFactsArbitrary, fc.array(outcomeArbitrary, { maxLength: 4 }), (facts, all_outcomes) => {
        const plan = planAttempts(facts);
        const all_results = [];
        for (const outcome of all_outcomes) {
            const attempt = nextAttempt(plan, all_results);
            if (attempt === null) break;
            assert.ok(!all_results.some(result => result.step_id === attempt.step_id));
            all_results.push({ step_id: attempt.step_id, outcome });
        }
        const has_success = all_results.some(result => result.outcome === 'ok');
        if (has_success) assert.equal(nextAttempt(plan, all_results), null);
        assert.deepEqual(all_results.map(result => result.step_id), plan.attempts.slice(0, all_results.length).map(attempt => attempt.step_id));
    }), runs);
});

test('the host comes from the override first, then the tool that runs the watchdog', () => {
    fc.assert(fc.property(fc.constantFrom(...ALL_HOSTS), fc.dictionary(fc.constantFrom('CLAUDECODE', 'CLAUDE_CODE_REMOTE', 'CODEX_SANDBOX'), fc.string()), (host, environment) => {
        assert.equal(detectHost({ ...environment, WATCHDOG_HOST: host }), host);
    }), runs);
    assert.equal(detectHost({ CLAUDECODE: '1', CLAUDE_CODE_REMOTE: 'true' }), 'claude-code-cloud');
    assert.equal(detectHost({ CLAUDECODE: '1' }), 'claude-code-local');
    assert.equal(detectHost({ CODEX_SANDBOX: 'seatbelt' }), 'codex');
    assert.equal(detectHost({}), 'shell');
});

test('worked example: Claude Code on a machine with two Claude accounts and no Codex', () => {
    const plan = planAttempts({
        host: 'claude-code-local', commands: { claude: true, codex: false, python: true },
        accounts: { claude: 2, codex: 0 }, broker_path: '/tools/account_broker.py', report_directory: '/tmp/reports',
    });
    assert.deepEqual(plan.attempts.map(attempt => attempt.argv), [[
        'python3', '/tools/account_broker.py', 'run', '--product', 'claude', '--report', join('/tmp/reports', 'haiku-medium.json'),
        'claude', '-p', '--model', 'haiku', '--effort', 'medium',
    ]]);
    assert.deepEqual(plan.skipped.map(skip => skip.step_id), ['luna-high', 'helium-low']);
});

test('worked example: Codex with one account runs Luna at high effort directly', () => {
    const plan = planAttempts({
        host: 'codex', commands: { claude: false, codex: true, python: true },
        accounts: { claude: 0, codex: 1 }, broker_path: '/tools/account_broker.py', report_directory: '/tmp/reports',
    });
    assert.deepEqual(plan.attempts.map(attempt => attempt.argv), [[
        'codex', 'exec', '--skip-git-repo-check', '-m', 'gpt-6-luna', '-c', 'model_reasoning_effort="high"', '-',
    ]]);
});

test('on Windows a command is found by its extension, and Python by either name', () => {
    const folder = mkdtempSync(join(tmpdir(), 'chooser-path-'));
    writeFileSync(join(folder, 'claude.cmd'), '');
    writeFileSync(join(folder, 'python.exe'), '');
    const environment = { Path: folder, PATHEXT: '.EXE;.CMD' };
    assert.equal(isOnPath('claude', environment, 'win32'), true);
    assert.equal(isOnPath('codex', environment, 'win32'), false);
    const facts = gatherFacts(environment, null, '.', 'win32');
    assert.deepEqual(facts.commands, { claude: true, codex: false, python: true });
    assert.equal(facts.python_command, 'python');
});

test('Python comes from the earliest folder on the path, whichever name it has', () => {
    const first_folder = mkdtempSync(join(tmpdir(), 'chooser-first-'));
    const later_folder = mkdtempSync(join(tmpdir(), 'chooser-later-'));
    writeFileSync(join(first_folder, 'python.exe'), '');
    writeFileSync(join(later_folder, 'python3.exe'), '');
    const facts = gatherFacts({ Path: `${first_folder};${later_folder}` }, null, '.', 'win32');
    assert.equal(facts.python_command, 'python');
});

test('the brokered attempt starts the Python that was found', () => {
    const plan = planAttempts({
        host: 'claude-code-local', commands: { claude: true, codex: false, python: true }, python_command: 'python',
        accounts: { claude: 3, codex: 0 }, broker_path: 'account_broker.py', report_directory: 'reports',
    });
    assert.equal(plan.attempts[0].argv[0], 'python');
});

test('an unknown host is refused', () => {
    assert.throws(() => planAttempts({ host: 'somewhere', commands: {}, accounts: {}, broker_path: null, report_directory: '.' }));
});
