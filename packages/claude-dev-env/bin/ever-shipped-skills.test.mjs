import { strict as assert } from 'node:assert';
import { test } from 'node:test';
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { EVER_SHIPPED_SKILL_NAMES } from './ever-shipped-skills.mjs';
import {
    MANAGED_SKILLS_DIRECTORY_NAME,
    PACKAGE_AGENTS_HOME_DIRECTORY_NAME,
} from './install-constants.mjs';

const THIS_DIRECTORY = dirname(fileURLToPath(import.meta.url));
const PACKAGE_DIRECTORY = dirname(THIS_DIRECTORY);

test('EVER_SHIPPED_SKILL_NAMES includes every current shipped skill', () => {
    const sourceSkillsDirectory = join(
        PACKAGE_DIRECTORY,
        PACKAGE_AGENTS_HOME_DIRECTORY_NAME,
        MANAGED_SKILLS_DIRECTORY_NAME,
    );
    const allCurrentSkillNames = readdirSync(sourceSkillsDirectory, { withFileTypes: true })
        .filter(eachEntry => eachEntry.isDirectory())
        .filter(eachEntry => existsSync(join(sourceSkillsDirectory, eachEntry.name, 'SKILL.md')))
        .map(eachEntry => eachEntry.name);
    const allUncoveredSkillNames = allCurrentSkillNames.filter(
        eachSkillName => !EVER_SHIPPED_SKILL_NAMES.has(eachSkillName),
    );

    assert.deepEqual(allUncoveredSkillNames, [], 'add each listed skill name to EVER_SHIPPED_SKILL_NAMES in bin/ever-shipped-skills.mjs');
});

test('EVER_SHIPPED_SKILL_NAMES retains the explicit test runner', () => {
    assert.ok(EVER_SHIPPED_SKILL_NAMES.has('test-runner'));
});

test('EVER_SHIPPED_SKILL_NAMES includes the pull request skill', () => {
    assert.equal(EVER_SHIPPED_SKILL_NAMES.has('pull-request'), true);
});

test('EVER_SHIPPED_SKILL_NAMES includes the pull request lifecycle skill', () => {
    assert.equal(EVER_SHIPPED_SKILL_NAMES.has('pr-lifecycle'), true);
});

test('EVER_SHIPPED_SKILL_NAMES includes the correction skill', () => {
    assert.equal(EVER_SHIPPED_SKILL_NAMES.has('correction'), true);
});

test('EVER_SHIPPED_SKILL_NAMES includes the search before acting skill', () => {
    assert.equal(EVER_SHIPPED_SKILL_NAMES.has('search-before-acting'), true);
});

test('EVER_SHIPPED_SKILL_NAMES includes the windows scheduled task skill', () => {
    assert.equal(EVER_SHIPPED_SKILL_NAMES.has('windows-scheduled-task'), true);
});

test('EVER_SHIPPED_SKILL_NAMES includes the mod playbooks skill', () => {
    assert.equal(EVER_SHIPPED_SKILL_NAMES.has('mod-playbooks'), true);
});

test('build-eval ships under its matching name without the retired active directory', () => {
    const sourceSkillsDirectory = join(
        PACKAGE_DIRECTORY,
        PACKAGE_AGENTS_HOME_DIRECTORY_NAME,
        MANAGED_SKILLS_DIRECTORY_NAME,
    );
    assert.ok(EVER_SHIPPED_SKILL_NAMES.has('build-eval'));
    assert.match(
        readFileSync(join(sourceSkillsDirectory, 'build-eval', 'SKILL.md'), 'utf8'),
        /^---\r?\nname: build-eval\r?\n/,
    );
    assert.equal(existsSync(join(sourceSkillsDirectory, 'plugin-eval-standalone-skill')), false);
});

test('EVER_SHIPPED_SKILL_NAMES retains the retired plugin eval standalone skill', () => {
    assert.equal(EVER_SHIPPED_SKILL_NAMES.has('plugin-eval-standalone-skill'), true);
});

test('EVER_SHIPPED_SKILL_NAMES includes the session continuity companion', () => {
    assert.equal(EVER_SHIPPED_SKILL_NAMES.has('session-continuity'), true);
});

test('EVER_SHIPPED_SKILL_NAMES includes the e-swarm and e-teamwork skills', () => {
    assert.equal(EVER_SHIPPED_SKILL_NAMES.has('e-swarm'), true);
    assert.equal(EVER_SHIPPED_SKILL_NAMES.has('e-teamwork'), true);
});

test('EVER_SHIPPED_SKILL_NAMES includes the full-send skill', () => {
    assert.equal(EVER_SHIPPED_SKILL_NAMES.has('full-send'), true);
});

test('EVER_SHIPPED_SKILL_NAMES retains retired doc-gist and source-command skills for pruning', () => {
    const sourceSkillsDirectory = join(
        PACKAGE_DIRECTORY,
        PACKAGE_AGENTS_HOME_DIRECTORY_NAME,
        MANAGED_SKILLS_DIRECTORY_NAME,
    );
    const allRetiredSkillNames = [
        'doc-gist',
        'source-command-commit',
        'source-command-docupdate',
        'source-command-hook-log-extract',
        'source-command-hook-log-init',
        'source-command-implement',
        'source-command-right-size',
        'source-command-stubcheck',
        'source-command-sum',
        'source-command-update-theme-db',
    ];
    for (const eachSkillName of allRetiredSkillNames) {
        assert.equal(EVER_SHIPPED_SKILL_NAMES.has(eachSkillName), true, eachSkillName);
        assert.equal(existsSync(join(sourceSkillsDirectory, eachSkillName)), false, eachSkillName);
    }
});
