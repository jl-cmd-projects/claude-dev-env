/**
 * On-disk tests for lookup pointers published from two profile roots
 * that a directory pointer joins, the way a runner service account's
 * `~/.claude` and `~/.agents` point at the owner's folders.
 */

import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { execFileSync } from 'node:child_process';
import {
    chmodSync,
    lstatSync,
    mkdirSync,
    mkdtempSync,
    readlinkSync,
    realpathSync,
    rmSync,
    symlinkSync,
    writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import {
    POINTER_ACTION_ALREADY_POINTING,
    POINTER_ACTION_CREATED,
    directoryPointerTypeForPlatform,
    ensureDirectoryPointer,
    ensureLinkedSkillFolder,
    isDirectoryPointerTo,
    isLinkToOtherDirectory,
} from './publish-directory-pointer.mjs';
import { normalizePathForComparison } from './resolve-install-root.mjs';

function makeJoinedProfiles() {
    const root = mkdtempSync(join(tmpdir(), 'cdev-profiles-'));
    const ownerProfile = join(root, 'owner');
    const serviceProfile = join(root, 'service');
    mkdirSync(join(ownerProfile, '.claude'), { recursive: true });
    mkdirSync(join(ownerProfile, '.agents', 'hooks'), { recursive: true });
    mkdirSync(join(ownerProfile, '.agents', 'skills', 'shipped-skill'), { recursive: true });
    writeFileSync(join(ownerProfile, '.agents', 'skills', 'shipped-skill', 'SKILL.md'), 'shipped\n');
    mkdirSync(serviceProfile, { recursive: true });
    const pointerType = directoryPointerTypeForPlatform();
    symlinkSync(join(ownerProfile, '.claude'), join(serviceProfile, '.claude'), pointerType);
    symlinkSync(join(ownerProfile, '.agents'), join(serviceProfile, '.agents'), pointerType);
    return { root, ownerProfile, serviceProfile };
}

function assertTargetUnderProfile(linkPath, profileDirectory) {
    const linkTarget = normalizePathForComparison(resolve(linkPath, '..', readlinkSync(linkPath)));
    const profilePrefix = `${normalizePathForComparison(realpathSync.native(profileDirectory))}/`;
    assert.ok(
        linkTarget.startsWith(profilePrefix),
        `${linkPath} targets ${linkTarget}, which is outside ${profilePrefix}`,
    );
}

function denyAgentsHomeOf(profileDirectory) {
    if (process.platform === 'win32') {
        const agentsPointer = join(profileDirectory, '.agents');
        const accountName = execFileSync('whoami', { encoding: 'utf8' }).trim();
        execFileSync('icacls', [agentsPointer, '/deny', `${accountName}:(RX)`, '/L'], { stdio: 'ignore' });
        return () => execFileSync('icacls', [agentsPointer, '/remove:d', accountName, '/L'], { stdio: 'ignore' });
    }
    chmodSync(profileDirectory, 0o000);
    return () => chmodSync(profileDirectory, 0o755);
}

function isTraversalDenied(entryPath) {
    try {
        lstatSync(entryPath);
        return false;
    } catch (readError) {
        return readError.code === 'EPERM' || readError.code === 'EACCES';
    }
}

test('a publish from the service root keeps the owner pointer spelled under the owner root', () => {
    const profiles = makeJoinedProfiles();
    try {
        const ownerHooksPointer = join(profiles.ownerProfile, '.claude', 'hooks');
        ensureDirectoryPointer(ownerHooksPointer, join(profiles.ownerProfile, '.agents', 'hooks'));

        const publication = ensureDirectoryPointer(
            join(profiles.serviceProfile, '.claude', 'hooks'),
            join(profiles.serviceProfile, '.agents', 'hooks'),
        );

        assert.equal(publication.action, POINTER_ACTION_ALREADY_POINTING);
        assertTargetUnderProfile(ownerHooksPointer, profiles.ownerProfile);
    } finally {
        rmSync(profiles.root, { recursive: true, force: true });
    }
});

test('a first publish from the service root writes the target under the owner root', () => {
    const profiles = makeJoinedProfiles();
    try {
        ensureDirectoryPointer(
            join(profiles.serviceProfile, '.claude', 'hooks'),
            join(profiles.serviceProfile, '.agents', 'hooks'),
        );

        assertTargetUnderProfile(join(profiles.ownerProfile, '.claude', 'hooks'), profiles.ownerProfile);
    } finally {
        rmSync(profiles.root, { recursive: true, force: true });
    }
});

test('a publish respells a pointer whose target is spelled through the service root', () => {
    const profiles = makeJoinedProfiles();
    try {
        const ownerHooksPointer = join(profiles.ownerProfile, '.claude', 'hooks');
        symlinkSync(
            join(profiles.serviceProfile, '.agents', 'hooks'),
            ownerHooksPointer,
            directoryPointerTypeForPlatform(),
        );
        assert.equal(
            isDirectoryPointerTo(ownerHooksPointer, join(profiles.ownerProfile, '.agents', 'hooks')),
            true,
        );

        const publication = ensureDirectoryPointer(
            join(profiles.serviceProfile, '.claude', 'hooks'),
            join(profiles.serviceProfile, '.agents', 'hooks'),
        );

        assert.notEqual(publication.action, POINTER_ACTION_CREATED);
        assertTargetUnderProfile(ownerHooksPointer, profiles.ownerProfile);
    } finally {
        rmSync(profiles.root, { recursive: true, force: true });
    }
});

test('a skill folder publish from the service root keeps every skill link under the owner root', () => {
    const profiles = makeJoinedProfiles();
    try {
        const ownerSkills = join(profiles.ownerProfile, '.claude', 'skills');
        ensureLinkedSkillFolder(ownerSkills, join(profiles.ownerProfile, '.agents', 'skills'));

        const { createdLinkPaths } = ensureLinkedSkillFolder(
            join(profiles.serviceProfile, '.claude', 'skills'),
            join(profiles.serviceProfile, '.agents', 'skills'),
        );

        assert.deepEqual(createdLinkPaths, []);
        assertTargetUnderProfile(join(ownerSkills, 'shipped-skill'), profiles.ownerProfile);
    } finally {
        rmSync(profiles.root, { recursive: true, force: true });
    }
});

test('an owner publish rewrites a skill link spelled through a profile the owner cannot read', (testContext) => {
    const profiles = makeJoinedProfiles();
    const ownerSkills = join(profiles.ownerProfile, '.claude', 'skills');
    const skillLink = join(ownerSkills, 'shipped-skill');
    let restoreTraversal = () => {};
    try {
        mkdirSync(ownerSkills, { recursive: true });
        symlinkSync(
            join(profiles.serviceProfile, '.agents', 'skills', 'shipped-skill'),
            skillLink,
            directoryPointerTypeForPlatform(),
        );
        restoreTraversal = denyAgentsHomeOf(profiles.serviceProfile);
        if (!isTraversalDenied(join(profiles.serviceProfile, '.agents', 'skills'))) {
            testContext.skip('this account reads every folder, so the denied profile cannot be built');
            return;
        }
        const ownerSkillTarget = join(profiles.ownerProfile, '.agents', 'skills', 'shipped-skill');
        assert.equal(isLinkToOtherDirectory(skillLink, ownerSkillTarget), false);

        ensureLinkedSkillFolder(ownerSkills, join(profiles.ownerProfile, '.agents', 'skills'));

        assertTargetUnderProfile(skillLink, profiles.ownerProfile);
    } finally {
        restoreTraversal();
        rmSync(profiles.root, { recursive: true, force: true });
    }
});
