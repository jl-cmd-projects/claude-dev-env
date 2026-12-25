import { readFileSync } from 'node:fs';
import { dirname } from 'node:path';
import { compareVersions, parseSemver } from './codex-dedup-skills.mjs';

export const ALLOW_DOWNGRADE_FLAG = '--allow-downgrade';

function installedVersion(manifestFilePath) {
    try {
        return JSON.parse(readFileSync(manifestFilePath, 'utf8'))?.version ?? null;
    } catch {
        return null;
    }
}

/**
 * Say why a package older than the installed one must stop, or return null when it may run.
 *
 * An older package treats every file that only the newer version ships as
 * stale and moves it away. A manifest that is missing, does not parse, or
 * names no usable version gives nothing to compare, so the run goes ahead.
 *
 * @param {object} options
 * @param {string} options.packageName
 * @param {string} options.packageVersion The running version.
 * @param {string} options.manifestFilePath The manifest the last install wrote.
 * @returns {string|null}
 */
export function olderPackageRefusal({ packageName, packageVersion, manifestFilePath }) {
    const priorVersion = installedVersion(manifestFilePath);
    if (!parseSemver(priorVersion) || compareVersions(packageVersion, priorVersion) >= 0) return null;
    return [
        `ERROR: this is ${packageName} ${packageVersion}, and the newer ${priorVersion} is installed. Nothing in ${dirname(manifestFilePath)} was changed.`,
        `Install the latest version with: npx ${packageName}@latest`,
        `To replace ${priorVersion} with ${packageVersion} on purpose, run this version again with ${ALLOW_DOWNGRADE_FLAG}.`,
    ].join('\n');
}
