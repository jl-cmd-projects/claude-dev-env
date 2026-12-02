import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { constants } from 'node:os';

function hasExpectedDigest(binary, expectedDigest) {
    try {
        return createHash('sha256').update(readFileSync(binary)).digest('hex') === expectedDigest;
    } catch {
        return false;
    }
}

const [binary, digest, subcommand, policy, python, script, ...scriptArgs] = process.argv.slice(2);
const commandOptions = { stdio: 'inherit', windowsHide: true };
const nativeArgs = subcommand === 'git-hook'
    ? ['git-hook', policy, '--fallback-python', python, '--fallback-shim', script, '--', ...scriptArgs]
    : ['managed-hook', policy, python, script, ...scriptArgs];
const native = hasExpectedDigest(binary, digest) ? spawnSync(binary, nativeArgs, commandOptions) : null;
const result = native && !native.error ? native : spawnSync(python, [script, ...scriptArgs], commandOptions);
if (result.error) console.error(result.error.message);
process.exitCode = result.status ?? (result.signal ? 128 + constants.signals[result.signal] : 1);
