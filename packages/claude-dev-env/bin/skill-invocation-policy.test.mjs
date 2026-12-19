import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { isModelInvocationDisabled } from './skill-invocation-policy.mjs';

const PACKAGE_DIRECTORY = dirname(dirname(fileURLToPath(import.meta.url)));
const SHIPPED_SKILLS_DIRECTORY = join(PACKAGE_DIRECTORY, '.agents', 'skills');
const CODEX_POLICY_RELATIVE_PATH = join('agents', 'openai.yaml');
const CODEX_IMPLICIT_INVOCATION_OFF = 'policy:\n  allow_implicit_invocation: false\n';

function skillWithManifest(manifestText) {
    const skillDirectory = mkdtempSync(join(tmpdir(), 'cdev-skill-policy-'));
    writeFileSync(join(skillDirectory, 'SKILL.md'), manifestText);
    return skillDirectory;
}

test('a frontmatter line disable-model-invocation: true turns model invocation off', () => {
    const skillDirectory = skillWithManifest('---\nname: quiet\ndescription: Hidden.\ndisable-model-invocation: true\n---\nBody.\n');
    try {
        assert.equal(isModelInvocationDisabled(skillDirectory), true);
    } finally {
        rmSync(skillDirectory, { recursive: true, force: true });
    }
});

test('CRLF frontmatter with the flag still turns model invocation off', () => {
    const skillDirectory = skillWithManifest('---\r\nname: quiet\r\ndisable-model-invocation: true\r\n---\r\nBody.\r\n');
    try {
        assert.equal(isModelInvocationDisabled(skillDirectory), true);
    } finally {
        rmSync(skillDirectory, { recursive: true, force: true });
    }
});

test('a skill without the flag, with the flag false, or naming it only in the body stays model-invocable', () => {
    for (const manifestText of [
        '---\nname: open\ndescription: Shown.\n---\nBody.\n',
        '---\nname: open\ndisable-model-invocation: false\n---\nBody.\n',
        '---\nname: open\n---\ndisable-model-invocation: true\n',
        'disable-model-invocation: true\n',
    ]) {
        const skillDirectory = skillWithManifest(manifestText);
        try {
            assert.equal(isModelInvocationDisabled(skillDirectory), false, manifestText);
        } finally {
            rmSync(skillDirectory, { recursive: true, force: true });
        }
    }
});

test('a folder without SKILL.md stays model-invocable', () => {
    const skillDirectory = mkdtempSync(join(tmpdir(), 'cdev-skill-policy-'));
    try {
        mkdirSync(join(skillDirectory, 'scripts'));
        assert.equal(isModelInvocationDisabled(skillDirectory), false);
    } finally {
        rmSync(skillDirectory, { recursive: true, force: true });
    }
});

test('each shipped skill carries the Codex implicit-invocation policy exactly when its SKILL.md turns model invocation off', () => {
    const allMismatches = [];
    for (const eachEntry of readdirSync(SHIPPED_SKILLS_DIRECTORY, { withFileTypes: true })) {
        if (!eachEntry.isDirectory()) continue;
        const skillDirectory = join(SHIPPED_SKILLS_DIRECTORY, eachEntry.name);
        const codexPolicyPath = join(skillDirectory, CODEX_POLICY_RELATIVE_PATH);
        const hasCodexPolicyOff = existsSync(codexPolicyPath)
            && readFileSync(codexPolicyPath, 'utf8') === CODEX_IMPLICIT_INVOCATION_OFF;
        if (isModelInvocationDisabled(skillDirectory) !== hasCodexPolicyOff) {
            allMismatches.push(eachEntry.name);
        }
    }
    assert.deepEqual(allMismatches, []);
});
