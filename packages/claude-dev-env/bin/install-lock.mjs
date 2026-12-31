import { mkdirSync, readdirSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

import { processIsRunning } from './write-file-atomically.mjs';

const LOCK_NAME_PATTERN = /^\.claude-dev-env-install\.(\d+)\.(\d+)\.lock$/;

/** Name the lock file of the run with this process id and start time, which no other run uses. */
export function installLockPath(managedRoot, processId, startedAt = Date.now()) {
    return join(managedRoot, `.claude-dev-env-install.${processId}.${startedAt}.lock`);
}

function findOtherRun(managedRoot, ownLockPath) {
    const leftoverAgeMilliseconds = 60 * 60 * 1000;
    for (const eachName of readdirSync(managedRoot)) {
        const [, processId, startedAt] = LOCK_NAME_PATTERN.exec(eachName)?.map(Number) ?? [];
        const lockPath = join(managedRoot, eachName);
        if (!processId || lockPath === ownLockPath) continue;
        const isRecent = Date.now() - startedAt < leftoverAgeMilliseconds;
        if (isRecent && processId !== process.pid && processIsRunning(processId)) return { processId, lockPath };
        rmSync(lockPath, { force: true });
    }
    return null;
}

/**
 * Hold the managed root until this process exits, waiting while another run holds it.
 *
 * Each run writes a lock file of its own and goes ahead when it finds no
 * other. Otherwise it takes its file back, waits a moment and tries again. The
 * file of an ended run, or one an hour old, is removed. A run that waits too
 * long says who holds the root and exits with status 1. A root that is a file
 * holds no lock; the caller's own check answers for it.
 *
 * @param {string} managedRoot The root the run changes.
 * @param {number} [waitMilliseconds] How long to wait for another run.
 * @returns {void}
 */
export function holdInstallLock(managedRoot, waitMilliseconds = 10 * 60 * 1000) {
    if (statSync(managedRoot, { throwIfNoEntry: false })?.isDirectory() === false) return;
    mkdirSync(managedRoot, { recursive: true });
    const ownLockPath = installLockPath(managedRoot, process.pid);
    const deadline = Date.now() + waitMilliseconds;
    const sleepCell = new Int32Array(new SharedArrayBuffer(4));
    let announcedProcessId = null;
    process.on('exit', () => rmSync(ownLockPath, { force: true }));
    while (true) {
        writeFileSync(ownLockPath, '');
        const otherRun = findOtherRun(managedRoot, ownLockPath);
        if (!otherRun) return;
        rmSync(ownLockPath, { force: true });
        const { processId, lockPath } = otherRun;
        if (Date.now() >= deadline) {
            console.error(
                `ERROR: another claude-dev-env run (process ${processId}) still holds ${lockPath}. Nothing in ${managedRoot} was changed.\n`
                + `Run this again once that run ends. If no run is going, delete ${lockPath} and run this again.`,
            );
            process.exit(1);
        }
        if (announcedProcessId !== processId) {
            console.log(`Waiting for another claude-dev-env run (process ${processId}) to finish in ${managedRoot}...`);
            announcedProcessId = processId;
        }
        Atomics.wait(sleepCell, 0, 0, 200 + Math.random() * 200);
    }
}
