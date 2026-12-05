/**
 * Publish Claude Code lookup paths that point into the agents home.
 *
 * Agents, hooks, and scripts live under the agents home. Claude Code discovers
 * them at `managedRoot/<name>`, so the installer writes those paths as
 * directory pointers (a POSIX symlink, or a Windows junction). The skills
 * lookup is a folder of pointers, one per shipped skill, so Claude reads
 * the shared skills while the agents home keeps the skill files and the plugin
 * links. One helper owns the create, refresh, and relocate steps.
 */

import {
    existsSync,
    lstatSync,
    mkdirSync,
    readlinkSync,
    readdirSync,
    realpathSync,
    renameSync,
    rmSync,
    statSync,
    symlinkSync,
    unlinkSync,
} from 'node:fs';
import { dirname, isAbsolute, join, relative, resolve, sep } from 'node:path';
import { normalizePathForComparison } from './resolve-install-root.mjs';

export const DIRECTORY_POINTER_TYPE_JUNCTION = 'junction';
export const DIRECTORY_POINTER_TYPE_DIR = 'dir';
export const POINTER_ACTION_ALREADY_POINTING = 'already-pointing';
export const POINTER_ACTION_CREATED = 'created';
export const POINTER_ACTION_RESPELLED = 'respelled';

const LINK_TARGET_NOT_A_LINK = 'not-a-link';
const LINK_TARGET_SAME_DIRECTORY = 'same-directory';
const LINK_TARGET_UNREADABLE = 'unreadable';
const LINK_TARGET_OTHER_DIRECTORY = 'other-directory';
const ACCESS_DENIED_ERROR_CODES = new Set(['EPERM', 'EACCES']);

/**
 * Directory-pointer type this host uses.
 *
 * Windows receives a junction so the pointer works without Developer Mode.
 * POSIX receives a directory symlink.
 *
 * @param {string} [platform]
 * @returns {typeof DIRECTORY_POINTER_TYPE_JUNCTION | typeof DIRECTORY_POINTER_TYPE_DIR}
 */
export function directoryPointerTypeForPlatform(platform = process.platform) {
    return platform === 'win32'
        ? DIRECTORY_POINTER_TYPE_JUNCTION
        : DIRECTORY_POINTER_TYPE_DIR;
}

/**
 * Report whether pointerPath is a directory pointer whose target is targetPath.
 *
 * Two spellings of one directory, such as a path through another profile's
 * junction onto this profile, compare equal by volume and file ID.
 *
 * @param {string} pointerPath
 * @param {string} targetPath
 * @returns {boolean}
 */
export function isDirectoryPointerTo(pointerPath, targetPath) {
    return classifyLinkTarget(pointerPath, targetPath) === LINK_TARGET_SAME_DIRECTORY;
}

/**
 * Report whether linkPath is a symbolic link that aims at a directory other
 * than targetPath.
 *
 * A link whose target this account cannot read is not counted: it is broken
 * for this account, so the installer may write it again.
 *
 * @param {string} linkPath
 * @param {string} targetPath
 * @returns {boolean}
 */
export function isLinkToOtherDirectory(linkPath, targetPath) {
    return classifyLinkTarget(linkPath, targetPath) === LINK_TARGET_OTHER_DIRECTORY;
}

/**
 * Make pointerPath a directory pointer to targetPath.
 *
 * The pointer's target is written as the target's physical path, so an install
 * from a profile whose home is a junction onto another profile writes the same
 * target as an install from the owning profile. A real directory already
 * sitting at the lookup path is merged into the target, then the pointer is
 * written. A pointer that already aims at the physical path is left in place.
 * A pointer that reaches the same directory through another spelling is
 * written again with the physical path.
 *
 * @param {string} pointerPath Claude Code lookup path (for example `~/.claude/skills`).
 * @param {string} targetPath Canonical directory (for example `~/.agents/skills`).
 * @param {{ pointerType?: string }} [options]
 * @returns {{ action: string, pointerPath: string, targetPath: string }}
 */
export function ensureDirectoryPointer(pointerPath, targetPath, options = {}) {
    const pointerType = options.pointerType ?? directoryPointerTypeForPlatform();
    const resolvedPointer = resolve(pointerPath);
    mkdirSync(resolve(targetPath), { recursive: true });
    const resolvedTarget = realpathSync.native(resolve(targetPath));

    const targetClass = classifyLinkTarget(resolvedPointer, resolvedTarget);
    if (targetClass === LINK_TARGET_SAME_DIRECTORY && isLinkSpelledAs(resolvedPointer, resolvedTarget)) {
        return {
            action: POINTER_ACTION_ALREADY_POINTING,
            pointerPath: resolvedPointer,
            targetPath: resolvedTarget,
        };
    }
    if (targetClass === LINK_TARGET_SAME_DIRECTORY) {
        unlinkSync(resolvedPointer);
        symlinkSync(resolvedTarget, resolvedPointer, pointerType);
        return {
            action: POINTER_ACTION_RESPELLED,
            pointerPath: resolvedPointer,
            targetPath: resolvedTarget,
        };
    }

    const pathKind = readPathKind(resolvedPointer);
    if (pathKind === 'symlink') {
        unlinkSync(resolvedPointer);
    } else if (pathKind === 'directory') {
        mergeDirectoryContents(resolvedPointer, resolvedTarget);
        rmSync(resolvedPointer, { recursive: true, force: true });
    } else if (pathKind === 'file') {
        throw new Error(
            `Cannot publish a directory pointer: ${resolvedPointer} is a file`,
        );
    }

    mkdirSync(dirname(resolvedPointer), { recursive: true });
    symlinkSync(resolvedTarget, resolvedPointer, pointerType);
    return {
        action: POINTER_ACTION_CREATED,
        pointerPath: resolvedPointer,
        targetPath: resolvedTarget,
    };
}

/**
 * Make lookupDirectory a folder with one directory pointer per directory in
 * installDirectory.
 *
 * A link at lookupDirectory, whether it aims at installDirectory or somewhere
 * else, is unlinked and the folder takes its place. The directory it aimed at
 * is left alone. A per-skill link that aims at another directory is left in
 * place. A per-skill link whose target this account cannot read, such as one
 * spelled through another account's profile, is written again with the
 * physical path. A link whose target under
 * installDirectory is gone is removed. A symbolic link inside installDirectory
 * is not linked here, which keeps plugin links out of this folder and leaves a
 * skill a user linked there without an entry. A
 * directory in lookupDirectory that installDirectory lacks is a personal skill
 * and stays where it is. A file in a same-named lookup directory that
 * installDirectory already holds moves to conflictBackupDirectory before the
 * merge, so a local edit survives.
 *
 * @param {string} lookupDirectory Claude lookup path (for example `~/.claude/skills`).
 * @param {string} installDirectory Canonical skills folder (for example `~/.agents/skills`).
 * @param {string} conflictBackupDirectory Folder that receives displaced lookup files.
 * @returns {{ createdLinkPaths: string[], linkPaths: string[] }} The links this
 *   call created, and every link to a directory in installDirectory after the call.
 */
export function ensureLinkedSkillFolder(lookupDirectory, installDirectory, conflictBackupDirectory) {
    const resolvedLookup = resolve(lookupDirectory);
    mkdirSync(resolve(installDirectory), { recursive: true });
    const resolvedInstall = realpathSync.native(resolve(installDirectory));

    const lookupKind = readPathKind(resolvedLookup);
    if (lookupKind === 'symlink') {
        unlinkSync(resolvedLookup);
        console.log(`  Replaced the link at ${resolvedLookup} with a folder of skill links`);
    } else if (lookupKind === 'file') {
        throw new Error(`Cannot publish linked skills: ${resolvedLookup} is a file`);
    }
    mkdirSync(resolvedLookup, { recursive: true });

    removeDanglingLinksInto(resolvedLookup, [resolve(installDirectory), resolvedInstall]);
    const createdLinkPaths = [];
    const linkPaths = [];
    for (const eachEntry of readdirSync(resolvedInstall, { withFileTypes: true })) {
        if (!eachEntry.isDirectory()) continue;
        const linkPath = join(resolvedLookup, eachEntry.name);
        const targetPath = join(resolvedInstall, eachEntry.name);
        if (isLinkToOtherDirectory(linkPath, targetPath)) continue;
        if (readPathKind(linkPath) === 'directory') {
            setAsideConflictingEntries(linkPath, targetPath, join(conflictBackupDirectory, eachEntry.name));
        }
        const publication = ensureDirectoryPointer(linkPath, targetPath);
        linkPaths.push(linkPath);
        if (publication.action === POINTER_ACTION_CREATED) {
            createdLinkPaths.push(linkPath);
        }
    }
    return { createdLinkPaths, linkPaths };
}

/**
 * Remove a directory pointer when it aims at the expected target.
 *
 * @param {string} pointerPath
 * @param {string} targetPath
 * @returns {boolean} True when this call unlinked the pointer.
 */
export function unlinkDirectoryPointerIfMatch(pointerPath, targetPath) {
    if (!isDirectoryPointerTo(pointerPath, targetPath)) {
        return false;
    }
    unlinkSync(pointerPath);
    return true;
}

/**
 * @param {string} absolutePath
 * @returns {'missing' | 'symlink' | 'directory' | 'file' | 'other'}
 */
export function readPathKind(absolutePath) {
    let stats;
    try {
        stats = lstatSync(absolutePath);
    } catch (readError) {
        if (readError && readError.code === 'ENOENT') {
            return 'missing';
        }
        throw readError;
    }
    if (stats.isSymbolicLink()) {
        return 'symlink';
    }
    if (stats.isDirectory()) {
        return 'directory';
    }
    if (stats.isFile()) {
        return 'file';
    }
    return 'other';
}

/**
 * Sort a link at linkPath by where its target lands relative to targetPath.
 *
 * Identical path spellings match without a read. Other spellings match when
 * both paths reach one directory, by volume and file ID. A volume that reports
 * file ID 0 has no usable ID, so its spellings match only as text. A target
 * this account may not read is reported as unreadable.
 *
 * @param {string} linkPath
 * @param {string} targetPath
 * @returns {typeof LINK_TARGET_NOT_A_LINK | typeof LINK_TARGET_SAME_DIRECTORY
 *   | typeof LINK_TARGET_UNREADABLE | typeof LINK_TARGET_OTHER_DIRECTORY}
 */
function classifyLinkTarget(linkPath, targetPath) {
    if (readPathKind(linkPath) !== 'symlink') {
        return LINK_TARGET_NOT_A_LINK;
    }
    if (isLinkSpelledAs(linkPath, targetPath)) {
        return LINK_TARGET_SAME_DIRECTORY;
    }
    const linkIdentity = readDirectoryIdentity(linkPath);
    if (linkIdentity === LINK_TARGET_UNREADABLE) {
        return LINK_TARGET_UNREADABLE;
    }
    const targetIdentity = readDirectoryIdentity(targetPath);
    if (
        linkIdentity
        && targetIdentity
        && targetIdentity !== LINK_TARGET_UNREADABLE
        && linkIdentity.ino !== 0n
        && linkIdentity.dev === targetIdentity.dev
        && linkIdentity.ino === targetIdentity.ino
    ) {
        return LINK_TARGET_SAME_DIRECTORY;
    }
    return LINK_TARGET_OTHER_DIRECTORY;
}

/**
 * @param {string} linkPath
 * @param {string} targetPath
 * @returns {boolean} True when the link's stored target spells targetPath.
 */
function isLinkSpelledAs(linkPath, targetPath) {
    const resolvedLinkTarget = resolve(dirname(linkPath), readlinkSync(linkPath));
    return normalizePathForComparison(resolvedLinkTarget)
        === normalizePathForComparison(resolve(targetPath));
}

/**
 * @param {string} directoryPath
 * @returns {{ dev: bigint, ino: bigint } | typeof LINK_TARGET_UNREADABLE | null}
 *   The volume and file ID, the unreadable marker, or null when nothing is there.
 */
function readDirectoryIdentity(directoryPath) {
    try {
        const stats = statSync(directoryPath, { bigint: true });
        return { dev: stats.dev, ino: stats.ino };
    } catch (readError) {
        if (readError && ACCESS_DENIED_ERROR_CODES.has(readError.code)) {
            return LINK_TARGET_UNREADABLE;
        }
        if (readError && (readError.code === 'ENOENT' || readError.code === 'ENOTDIR')) {
            return null;
        }
        throw readError;
    }
}

/**
 * Remove links in lookupDirectory whose target sits under one spelling of the
 * install folder and no longer exists.
 *
 * @param {string} lookupDirectory
 * @param {string[]} allInstallDirectorySpellings The path the caller named and its physical path.
 * @returns {void}
 */
function removeDanglingLinksInto(lookupDirectory, allInstallDirectorySpellings) {
    for (const eachEntry of readdirSync(lookupDirectory, { withFileTypes: true })) {
        if (!eachEntry.isSymbolicLink()) continue;
        const linkPath = join(lookupDirectory, eachEntry.name);
        const linkTarget = resolve(lookupDirectory, readlinkSync(linkPath));
        const targetIsInside = allInstallDirectorySpellings.some((eachSpelling) => {
            const targetOffset = relative(eachSpelling, linkTarget);
            return targetOffset !== ''
                && !isAbsolute(targetOffset)
                && targetOffset.split(sep)[0] !== '..';
        });
        if (targetIsInside && !existsSync(linkPath)) {
            unlinkSync(linkPath);
        }
    }
}

/**
 * Move each entry in sourceDirectory that destinationDirectory already holds
 * into backupDirectory, keeping its relative path. A directory that exists on
 * both sides is walked the same way. Entries the destination lacks stay in
 * place for the merge that follows.
 *
 * @param {string} sourceDirectory
 * @param {string} destinationDirectory
 * @param {string} backupDirectory
 * @returns {void}
 */
function setAsideConflictingEntries(sourceDirectory, destinationDirectory, backupDirectory) {
    for (const eachEntry of readdirSync(sourceDirectory, { withFileTypes: true })) {
        const sourceChild = join(sourceDirectory, eachEntry.name);
        const destinationChild = join(destinationDirectory, eachEntry.name);
        if (!existsSync(destinationChild)) continue;
        if (eachEntry.isDirectory() && readPathKind(destinationChild) === 'directory') {
            setAsideConflictingEntries(sourceChild, destinationChild, join(backupDirectory, eachEntry.name));
            continue;
        }
        mkdirSync(backupDirectory, { recursive: true });
        renameSync(sourceChild, join(backupDirectory, eachEntry.name));
        console.log(`  Kept the local copy of ${sourceChild} in ${backupDirectory}`);
    }
}

/**
 * Move unique entries from sourceDirectory into destinationDirectory.
 *
 * An entry that already exists at the destination stays there. Nested
 * directories merge the same way. Leftover source entries are removed by the
 * caller with the source directory.
 *
 * @param {string} sourceDirectory
 * @param {string} destinationDirectory
 * @returns {void}
 */
function mergeDirectoryContents(sourceDirectory, destinationDirectory) {
    mkdirSync(destinationDirectory, { recursive: true });
    const allEntries = readdirSync(sourceDirectory, { withFileTypes: true });
    for (const eachEntry of allEntries) {
        const sourceChild = join(sourceDirectory, eachEntry.name);
        const destinationChild = join(destinationDirectory, eachEntry.name);
        if (!existsSync(destinationChild)) {
            renameSync(sourceChild, destinationChild);
            continue;
        }
        if (eachEntry.isDirectory() && readPathKind(destinationChild) === 'directory') {
            mergeDirectoryContents(sourceChild, destinationChild);
        }
    }
}
