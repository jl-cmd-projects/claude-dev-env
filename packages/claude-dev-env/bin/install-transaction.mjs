/**
 * Install, update, and uninstall transaction journal for claude-dev-env.
 *
 * Captures the prior managed installation, runs mutations, and restores
 * settings, manifest, managed files, and core.hooksPath when any phase fails.
 *
 * ::
 *
 *     const snapshot = capturePriorInstallSnapshot({ managedRoot, ... })
 *     try {
 *       runWithInstallTransaction({ snapshot, faultPhase, runMutations })
 *     } catch {
 *       // prior installation restored
 *     }
 */

import {
    chmodSync,
    closeSync,
    copyFileSync,
    existsSync,
    lstatSync,
    mkdirSync,
    mkdtempSync,
    openSync,
    readFileSync,
    readdirSync,
    readlinkSync,
    realpathSync,
    rmdirSync,
    rmSync,
    statSync,
    symlinkSync,
    unlinkSync,
    writeFileSync,
} from 'node:fs';
import { dirname, isAbsolute, join, parse, resolve, sep } from 'node:path';
import { execFileSync } from 'node:child_process';
import { ADDITIONAL_SETTINGS_BLOB_PREFIX } from './install-constants.mjs';
import { directoryPointerTypeForPlatform } from './publish-directory-pointer.mjs';
import { normalizePathForComparison } from './resolve-install-root.mjs';
import { writeFileAtomically } from './write-file-atomically.mjs';

/** Env var that forces a throw after a named mutation phase (tests only). */
export const INSTALL_FAULT_ENV = 'CLAUDE_DEV_ENV_INSTALL_FAULT';

/** Journal directory name under the managed root. */
export const TRANSACTION_JOURNAL_DIRECTORY_NAME = '.claude-dev-env-txn';

export const FAULT_PHASES = Object.freeze({
    AFTER_FILE_STAGING: 'after_file_staging',
    AFTER_SETTINGS_WRITE: 'after_settings_write',
    AFTER_GIT_CONFIG: 'after_git_config',
    AFTER_MANIFEST_WRITE: 'after_manifest_write',
    BEFORE_DURABLE_PROMOTION: 'before_durable_promotion',
    AFTER_LINK_PUBLICATION: 'after_link_publication',
});

const ALL_FAULT_PHASE_VALUES = Object.freeze(Object.values(FAULT_PHASES));

const META_FILE_NAME = 'meta.json';
const SETTINGS_BLOB_NAME = 'settings.json';
const MANIFEST_BLOB_NAME = 'manifest.json';
const FILES_PACK_NAME = 'files.pack';
const ENTRY_KIND_FILE = 'file';
const ENTRY_KIND_SYMLINK = 'symlink';
const ENTRY_KIND_MISSING = 'missing';

/**
 * Fault injection that aborts the install after a named phase.
 */
export class InstallTransactionFaultError extends Error {
    /**
     * @param {string} phase
     */
    constructor(phase) {
        super(`Install fault injection at phase: ${phase}`);
        this.name = 'InstallTransactionFaultError';
        this.phase = phase;
    }
}

/**
 * Read the configured fault phase from the environment, or null.
 *
 * @param {NodeJS.ProcessEnv} [environment]
 * @returns {string|null}
 */
export function resolveFaultPhaseFromEnvironment(environment = process.env) {
    const rawPhase = environment[INSTALL_FAULT_ENV];
    if (!rawPhase) {
        return null;
    }
    if (!ALL_FAULT_PHASE_VALUES.includes(rawPhase)) {
        throw new Error(
            `Unknown ${INSTALL_FAULT_ENV} value "${rawPhase}". `
            + `Expected one of: ${ALL_FAULT_PHASE_VALUES.join(', ')}`,
        );
    }
    return rawPhase;
}

/**
 * Throw when the current phase matches the active fault phase.
 *
 * @param {string} currentPhase
 * @param {string|null|undefined} faultPhase
 * @returns {void}
 */
export function throwIfFaultPhase(currentPhase, faultPhase) {
    if (faultPhase && faultPhase === currentPhase) {
        throw new InstallTransactionFaultError(currentPhase);
    }
}

/**
 * Read global core.hooksPath, or null when unset.
 *
 * @param {{ execFileSync?: typeof execFileSync, env?: NodeJS.ProcessEnv }} [io]
 * @returns {string|null}
 */
export function readGlobalCoreHooksPath(io = {}) {
    const execFile = io.execFileSync || execFileSync;
    const environment = io.env || process.env;
    try {
        const value = execFile('git', ['config', '--global', '--get', 'core.hooksPath'], {
            encoding: 'utf8',
            stdio: ['ignore', 'pipe', 'pipe'],
            env: environment,
        });
        const trimmed = String(value).trim();
        return trimmed === '' ? null : trimmed;
    } catch (readError) {
        if (readError && readError.status === 1) {
            return null;
        }
        return null;
    }
}

/**
 * Write or clear global core.hooksPath.
 *
 * @param {string|null} hooksPath
 * @param {{ execFileSync?: typeof execFileSync, env?: NodeJS.ProcessEnv }} [io]
 * @returns {void}
 */
export function writeGlobalCoreHooksPath(hooksPath, io = {}) {
    const execFile = io.execFileSync || execFileSync;
    const environment = io.env || process.env;
    if (hooksPath === null || hooksPath === undefined || hooksPath === '') {
        try {
            execFile('git', ['config', '--global', '--unset', 'core.hooksPath'], {
                stdio: 'ignore',
                env: environment,
            });
        } catch (unsetError) {
            if (unsetError && (unsetError.status === 1 || unsetError.status === 5)) {
                return;
            }
            throw unsetError;
        }
        return;
    }
    execFile('git', ['config', '--global', 'core.hooksPath', hooksPath], {
        stdio: 'ignore',
        env: environment,
    });
}

/**
 * @param {string} targetPath
 * @param {typeof lstatSync} lstat
 * @returns {import('node:fs').Stats | null}
 */
function lstatOrNull(targetPath, lstat) {
    try {
        return lstat(targetPath);
    } catch {
        return null;
    }
}

/**
 * @param {string} absolutePath
 * @param {{ lstatSync?: typeof lstatSync, readlinkSync?: typeof readlinkSync, statSync?: typeof statSync }} io
 * @returns {{ kind: string, mode?: number, linkTarget?: string, isDirectoryLink?: boolean }}
 */
function classifyPath(absolutePath, io) {
    const lstat = io.lstatSync || lstatSync;
    const readlink = io.readlinkSync || readlinkSync;
    const stat = io.statSync || statSync;
    const stats = lstatOrNull(absolutePath, lstat);
    if (!stats) {
        return { kind: ENTRY_KIND_MISSING };
    }
    if (stats.isSymbolicLink()) {
        let isDirectoryLink = false;
        try {
            isDirectoryLink = stat(absolutePath).isDirectory();
        } catch {}
        return { kind: ENTRY_KIND_SYMLINK, linkTarget: readlink(absolutePath), isDirectoryLink };
    }
    if (stats.isFile()) {
        return { kind: ENTRY_KIND_FILE, mode: stats.mode };
    }
    return { kind: ENTRY_KIND_MISSING };
}

/**
 * Append each prior file to one pack file, where the journal keeps them until the run ends.
 *
 * A file per journal entry costs a create and a delete each, and a home holds
 * over two thousand managed files.
 *
 * @param {string} packPath The pack file to write.
 * @param {ReadonlyArray<unknown>} allPriorPaths The managed paths to record.
 * @param {object} io Replacement filesystem calls.
 * @returns {Array<{ absolutePath: string, kind: string, offset?: number, byteLength?: number, mode?: number, linkTarget?: string, isDirectoryLink?: boolean }>}
 */
function packPriorFiles(packPath, allPriorPaths, io) {
    const packDescriptor = openSync(packPath, 'w');
    let offset = 0;
    try {
        return allPriorPaths
            .filter(eachPath => typeof eachPath === 'string' && eachPath.trim() !== '')
            .map((absolutePath) => {
                const entry = { absolutePath, ...classifyPath(absolutePath, io) };
                if (entry.kind !== ENTRY_KIND_FILE) return entry;
                const content = readFileSync(absolutePath);
                writeFileSync(packDescriptor, content);
                const packedEntry = { ...entry, offset, byteLength: content.length };
                offset += content.length;
                return packedEntry;
            });
    } finally {
        closeSync(packDescriptor);
    }
}

export function capturePriorInstallSnapshot(input) {
    const io = input.io || {};
    const exists = io.existsSync || existsSync;
    const lstat = io.lstatSync || lstatSync;
    const mkdir = io.mkdirSync || mkdirSync;
    const mkdtemp = io.mkdtempSync || mkdtempSync;
    const copyFile = io.copyFileSync || copyFileSync;
    const writeFile = io.writeFileSync || writeFileSync;
    const journalParent = input.journalParentDirectory
        || join(input.managedRoot, TRANSACTION_JOURNAL_DIRECTORY_NAME);
    mkdir(journalParent, { recursive: true });
    const journalRoot = mkdtemp(join(journalParent, 'run-'));

    const allSettingsPaths = [
        input.settingsPath,
        ...(Array.isArray(input.additionalSettingsPaths) ? input.additionalSettingsPaths : []),
    ].filter((eachPath, index, allPaths) => (
        typeof eachPath === 'string'
        && eachPath !== ''
        && allPaths.indexOf(eachPath) === index
    ));
    const settingsSnapshots = allSettingsPaths.map((settingsPath, index) => {
        const settingsExisted = exists(settingsPath);
        const hasPriorLink = lstatOrNull(settingsPath, lstat)?.isSymbolicLink() === true;
        const blobName = index === 0
            ? SETTINGS_BLOB_NAME
            : `${ADDITIONAL_SETTINGS_BLOB_PREFIX}${index}.json`;
        if (settingsExisted) copyFile(settingsPath, join(journalRoot, blobName));
        return { path: settingsPath, existed: settingsExisted, hasPriorLink, blobName };
    });
    const primarySettingsSnapshot = settingsSnapshots[0];

    const manifestExisted = exists(input.manifestFilePath);
    const hasPriorManifestLink = lstatOrNull(input.manifestFilePath, lstat)?.isSymbolicLink() === true;
    if (manifestExisted) {
        copyFile(input.manifestFilePath, join(journalRoot, MANIFEST_BLOB_NAME));
    }
    const priorHooksPath = readGlobalCoreHooksPath(io);
    const allFileEntries = packPriorFiles(
        join(journalRoot, FILES_PACK_NAME),
        Array.isArray(input.priorManifestFiles) ? input.priorManifestFiles : [],
        io,
    );

    const meta = {
        managedRoot: input.managedRoot,
        settingsPath: input.settingsPath,
        manifestFilePath: input.manifestFilePath,
        settingsSnapshots,
        settingsExisted: primarySettingsSnapshot?.existed ?? false,
        manifestExisted,
        hasPriorManifestLink,
        priorHooksPath,
        allFileEntries,
    };
    writeFile(join(journalRoot, META_FILE_NAME), `${JSON.stringify(meta, null, 2)}\n`);

    return Object.freeze({
        journalRoot,
        managedRoot: input.managedRoot,
        settingsPath: input.settingsPath,
        manifestFilePath: input.manifestFilePath,
        settingsSnapshots: Object.freeze(settingsSnapshots.map(eachSnapshot => Object.freeze(eachSnapshot))),
        settingsExisted: primarySettingsSnapshot?.existed ?? false,
        manifestExisted,
        hasPriorManifestLink,
        priorHooksPath,
        allFileEntries: Object.freeze(allFileEntries.map((eachEntry) => Object.freeze({ ...eachEntry }))),
    });
}

/**
 * Split a path into parent directory and leaf name without lexically collapsing
 * `..` segments, so the OS resolves symlinks before `..`.
 *
 * @param {string} rawPath
 * @returns {{ trimmedPath: string, parentDirectory: string, leafName: string }}
 */
function splitParentAndLeaf(rawPath) {
    const isWindows = process.platform === 'win32';
    let candidate;
    if (isAbsolute(rawPath)) {
        candidate = rawPath;
    } else if (isWindows && /^[A-Za-z]:/.test(rawPath)) {
        const driveWorkingDirectory = resolve(rawPath.slice(0, 2));
        const relativeSuffix = rawPath.slice(2);
        candidate = relativeSuffix ? `${driveWorkingDirectory}${sep}${relativeSuffix}` : driveWorkingDirectory;
    } else {
        candidate = `${process.cwd()}${sep}${rawPath}`;
    }
    const rootLength = parse(candidate).root.length;
    let end = candidate.length;
    while (end > rootLength && (candidate[end - 1] === '/' || (isWindows && candidate[end - 1] === '\\'))) {
        end -= 1;
    }
    const trimmedPath = candidate.slice(0, end);
    if (trimmedPath.length <= rootLength) {
        return { trimmedPath, parentDirectory: trimmedPath, leafName: '' };
    }
    const lastSlash = trimmedPath.lastIndexOf('/');
    const lastBackslash = isWindows ? trimmedPath.lastIndexOf('\\') : -1;
    const separatorIndex = Math.max(lastSlash, lastBackslash);
    if (separatorIndex < rootLength) {
        return {
            trimmedPath,
            parentDirectory: trimmedPath.slice(0, rootLength),
            leafName: trimmedPath.slice(rootLength),
        };
    }
    return {
        trimmedPath,
        parentDirectory: trimmedPath.slice(0, separatorIndex),
        leafName: trimmedPath.slice(separatorIndex + 1),
    };
}

/**
 * Resolve a directory path to its physical location with a per-restore cache.
 *
 * @param {string} directoryPath
 * @param {(path: string) => string} resolvePhysicalPath
 * @param {Map<string, string>} physicalParentByPath
 * @returns {string}
 */
function resolvePhysicalDirectory(directoryPath, resolvePhysicalPath, physicalParentByPath) {
    let physicalDirectory = physicalParentByPath.get(directoryPath);
    if (physicalDirectory === undefined) {
        try {
            physicalDirectory = resolvePhysicalPath(directoryPath);
        } catch {
            physicalDirectory = resolve(directoryPath);
        }
        physicalParentByPath.set(directoryPath, physicalDirectory);
    }
    return physicalDirectory;
}

/**
 * Map a filesystem path to a canonical key for its directory entry slot.
 *
 * Resolves symlinks and junctions on the parent directory while keeping the
 * leaf name intact, so two spellings of the same directory entry compare equal
 * without collapsing a link onto its target.
 *
 * @param {string} absolutePath
 * @param {(path: string) => string} resolvePhysicalPath
 * @param {Map<string, string>} physicalParentByPath
 * @returns {string}
 */
function canonicalEntrySlotKey(absolutePath, resolvePhysicalPath, physicalParentByPath) {
    const { trimmedPath, parentDirectory, leafName } = splitParentAndLeaf(absolutePath);
    if (leafName === '' || leafName === '.' || leafName === '..') {
        return normalizePathForComparison(
            resolvePhysicalDirectory(trimmedPath, resolvePhysicalPath, physicalParentByPath),
        );
    }
    const physicalParent = resolvePhysicalDirectory(
        parentDirectory,
        resolvePhysicalPath,
        physicalParentByPath,
    );
    return normalizePathForComparison(join(physicalParent, leafName));
}

/**
 * Clean up a path that did not exist before the install.
 *
 * Keeps a pre-existing dangling symlink intact while removing any regular
 * target file created through it during the failed install.
 *
 * @param {string} entryPath
 * @param {boolean} hasPriorLink
 * @param {typeof lstatSync} lstat
 * @param {(path: string) => string} resolvePhysicalPath
 * @param {typeof unlinkSync} unlink
 * @returns {void}
 */
function cleanupAbsentPriorEntry(entryPath, hasPriorLink, lstat, resolvePhysicalPath, unlink) {
    const stats = lstatOrNull(entryPath, lstat);
    if (!stats) {
        return;
    }
    if (hasPriorLink && stats.isSymbolicLink()) {
        try {
            const targetPath = resolvePhysicalPath(entryPath);
            const targetStats = lstatOrNull(targetPath, lstat);
            if (targetStats && targetStats.isFile()) {
                unlink(targetPath);
            }
        } catch {}
        return;
    }
    if (stats.isFile() || stats.isSymbolicLink()) {
        try {
            unlink(entryPath);
        } catch {}
    }
}

export function restorePriorInstallSnapshot(snapshot, options = {}) {
    const io = options.io || {};
    const copyFile = io.copyFileSync || copyFileSync;
    const mkdir = io.mkdirSync || mkdirSync;
    const unlink = io.unlinkSync || unlinkSync;
    const readlink = io.readlinkSync || readlinkSync;
    const symlink = io.symlinkSync || symlinkSync;
    const lstat = io.lstatSync || lstatSync;
    const stat = io.statSync || statSync;
    const resolvePhysicalPath = io.realpathSync || realpathSync.native;

    const packedFiles = readFileSync(join(snapshot.journalRoot, FILES_PACK_NAME));
    const settingsSnapshots = snapshot.settingsSnapshots?.length > 0
        ? snapshot.settingsSnapshots
        : [{
            path: snapshot.settingsPath,
            existed: snapshot.settingsExisted,
            blobName: SETTINGS_BLOB_NAME,
        }];
    for (const eachEntry of snapshot.allFileEntries) {
        if (eachEntry.kind === ENTRY_KIND_SYMLINK && eachEntry.linkTarget) {
            let hasMatchingLink = false;
            try {
                if (lstat(eachEntry.absolutePath).isSymbolicLink()) {
                    hasMatchingLink = readlink(eachEntry.absolutePath) === eachEntry.linkTarget;
                }
            } catch {}
            if (hasMatchingLink) {
                continue;
            }
        }
        const existingStats = lstatOrNull(eachEntry.absolutePath, lstat);
        let isBlockedBySymlink = false;
        if (existingStats && (existingStats.isFile() || existingStats.isSymbolicLink())) {
            try {
                unlink(eachEntry.absolutePath);
            } catch {
                isBlockedBySymlink = existingStats.isSymbolicLink();
            }
        }
        if (eachEntry.kind === ENTRY_KIND_FILE) {
            if (!isBlockedBySymlink) {
                const { absolutePath, offset, byteLength, mode } = eachEntry;
                mkdir(dirname(absolutePath), { recursive: true });
                writeFileSync(absolutePath, packedFiles.subarray(offset, offset + byteLength));
                chmodSync(absolutePath, mode);
            }
        } else if (eachEntry.kind === ENTRY_KIND_SYMLINK && eachEntry.linkTarget) {
            mkdir(dirname(eachEntry.absolutePath), { recursive: true });
            let isDirectoryTarget = eachEntry.isDirectoryLink === true;
            if (!isDirectoryTarget) {
                try {
                    const resolvedTarget = resolve(dirname(eachEntry.absolutePath), eachEntry.linkTarget);
                    isDirectoryTarget = stat(resolvedTarget).isDirectory();
                } catch {}
            }
            try {
                if (isDirectoryTarget) {
                    symlink(eachEntry.linkTarget, eachEntry.absolutePath, directoryPointerTypeForPlatform());
                } else {
                    symlink(eachEntry.linkTarget, eachEntry.absolutePath);
                }
            } catch {}
        }
    }

    const physicalParentByPath = new Map();
    const entrySlotKey = (eachPath) => canonicalEntrySlotKey(
        eachPath,
        resolvePhysicalPath,
        physicalParentByPath,
    );
    const protectedSlotKeys = new Set([
        ...snapshot.allFileEntries
            .filter((eachEntry) => typeof eachEntry.absolutePath === 'string' && eachEntry.absolutePath !== '')
            .map((eachEntry) => entrySlotKey(eachEntry.absolutePath)),
        ...settingsSnapshots
            .filter((eachSnapshot) => typeof eachSnapshot.path === 'string' && eachSnapshot.path !== '')
            .map((eachSnapshot) => entrySlotKey(eachSnapshot.path)),
        ...(typeof snapshot.manifestFilePath === 'string' && snapshot.manifestFilePath !== ''
            ? [entrySlotKey(snapshot.manifestFilePath)]
            : []),
    ]);
    const allWrittenPaths = Array.isArray(options.allWrittenPaths) ? options.allWrittenPaths : [];
    for (const eachWrittenPath of allWrittenPaths) {
        if (typeof eachWrittenPath !== 'string' || eachWrittenPath === '') {
            continue;
        }
        if (protectedSlotKeys.has(entrySlotKey(eachWrittenPath))) {
            continue;
        }
        const stats = lstatOrNull(eachWrittenPath, lstat);
        if (stats && (stats.isFile() || stats.isSymbolicLink())) {
            try {
                unlink(eachWrittenPath);
            } catch {}
        }
    }

    for (const eachSnapshot of settingsSnapshots) {
        if (eachSnapshot.existed) {
            mkdir(dirname(eachSnapshot.path), { recursive: true });
            writeFileAtomically(eachSnapshot.path, readFileSync(join(snapshot.journalRoot, eachSnapshot.blobName)));
        } else {
            cleanupAbsentPriorEntry(
                eachSnapshot.path,
                eachSnapshot.hasPriorLink === true,
                lstat,
                resolvePhysicalPath,
                unlink,
            );
        }
    }

    if (snapshot.manifestExisted) {
        const manifestStats = lstatOrNull(snapshot.manifestFilePath, lstat);
        if (snapshot.hasPriorManifestLink === true && manifestStats && manifestStats.isSymbolicLink()) {
            mkdir(dirname(snapshot.manifestFilePath), { recursive: true });
            writeFileAtomically(snapshot.manifestFilePath, readFileSync(join(snapshot.journalRoot, MANIFEST_BLOB_NAME)));
        } else {
            let isManifestBlockedBySymlink = false;
            if (manifestStats && manifestStats.isSymbolicLink()) {
                try {
                    unlink(snapshot.manifestFilePath);
                } catch {
                    isManifestBlockedBySymlink = true;
                }
            }
            if (!isManifestBlockedBySymlink) {
                mkdir(dirname(snapshot.manifestFilePath), { recursive: true });
                copyFile(join(snapshot.journalRoot, MANIFEST_BLOB_NAME), snapshot.manifestFilePath);
            }
        }
    } else {
        cleanupAbsentPriorEntry(
            snapshot.manifestFilePath,
            snapshot.hasPriorManifestLink === true,
            lstat,
            resolvePhysicalPath,
            unlink,
        );
    }
    writeGlobalCoreHooksPath(options.isHooksPathReleased ? null : snapshot.priorHooksPath, io);
}

/**
 * Remove the journal directory after a successful commit.
 *
 * @param {ReturnType<typeof capturePriorInstallSnapshot>} snapshot
 * @param {{ rmSync?: typeof rmSync, readdirSync?: typeof readdirSync, rmdirSync?: typeof rmdirSync }} [io]
 * @returns {void}
 */
export function discardInstallTransactionJournal(snapshot, io = {}) {
    const removeTree = io.rmSync || rmSync;
    const readDirectory = io.readdirSync || readdirSync;
    const removeDirectory = io.rmdirSync || rmdirSync;
    try {
        removeTree(snapshot.journalRoot, { recursive: true, force: true });
    } catch {
        // journal cleanup is best-effort after a successful install
    }
    const journalParent = dirname(snapshot.journalRoot);
    try {
        if (readDirectory(journalParent).length === 0) {
            removeDirectory(journalParent);
        }
    } catch {
        // parent cleanup is best-effort
    }
}

/**
 * Run install mutations inside a snapshot/restore transaction.
 *
 * @param {{
 *   snapshot: ReturnType<typeof capturePriorInstallSnapshot>,
 *   faultPhase?: string|null,
 *   runMutations: (helpers: {
 *     throwIfFault: (phase: string) => void,
 *     recordWrittenPath: (absolutePath: string) => void,
 *     syncWrittenPaths: (allPaths: string[]) => void,
 *     releaseGlobalHooksPath: () => void,
 *   }) => void,
 *   io?: object,
 * }} input
 * @returns {void}
 */
export function runWithInstallTransaction(input) {
    const io = input.io || {};
    /** @type {string[]} */
    const allWrittenPaths = [];
    let isHooksPathReleased = false;
    const faultPhase = input.faultPhase === undefined
        ? resolveFaultPhaseFromEnvironment(process.env)
        : input.faultPhase;

    try {
        input.runMutations({
            throwIfFault: (phase) => throwIfFaultPhase(phase, faultPhase),
            recordWrittenPath: (absolutePath) => {
                if (typeof absolutePath === 'string' && absolutePath !== '') {
                    allWrittenPaths.push(absolutePath);
                }
            },
            syncWrittenPaths: (allPaths) => {
                allWrittenPaths.length = 0;
                for (const eachPath of allPaths) {
                    if (typeof eachPath === 'string' && eachPath !== '') {
                        allWrittenPaths.push(eachPath);
                    }
                }
            },
            releaseGlobalHooksPath: () => {
                isHooksPathReleased = true;
            },
        });
        discardInstallTransactionJournal(input.snapshot, io);
    } catch (mutationError) {
        try {
            restorePriorInstallSnapshot(input.snapshot, { allWrittenPaths, io, isHooksPathReleased });
        } catch (restoreError) {
            const mutationMessage = mutationError instanceof Error
                ? mutationError.message
                : String(mutationError);
            const restoreMessage = restoreError instanceof Error
                ? restoreError.message
                : String(restoreError);
            throw new Error(
                `Install failed (${mutationMessage}) and restore also failed (${restoreMessage})`,
            );
        }
        try {
            discardInstallTransactionJournal(input.snapshot, io);
        } catch {
            // journal cleanup is best-effort after restore
        }
        throw mutationError;
    }
}
