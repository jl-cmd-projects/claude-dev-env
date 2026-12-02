import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

test('the Git Node launcher forwards argv and stdin through an absolute fallback executable', t => {
    const scratch = mkdtempSync(join(tmpdir(), 'cde-native-inline-'));
    t.after(() => rmSync(scratch, { recursive: true, force: true }));
    const fallback = join(scratch, 'fallback fixture.mjs');
    writeFileSync(fallback, `import { readFileSync } from 'node:fs';
process.stdout.write(JSON.stringify([process.argv[2], readFileSync(0, 'utf8')]));
process.exitCode = 127;
`);
    const launcher = fileURLToPath(new URL('../hooks/managed_native_hook_launcher.mjs', import.meta.url));
    const env = Object.fromEntries(Object.entries(process.env).filter(([key]) => key.toLowerCase() !== 'path'));
    const argv = [
        launcher, join(scratch, 'missing binary'), '0'.repeat(64), 'pre-push',
        process.execPath, fallback, 'argument with spaces',
    ];
    const result = spawnSync(process.execPath, argv, { cwd: scratch, env, input: 'payload', encoding: 'utf8' });
    assert.equal(result.status, 127, result.stderr);
    assert.deepEqual(JSON.parse(result.stdout), ['argument with spaces', 'payload']);
});
