import { copyFileSync, lstatSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, relative, resolve, sep } from 'node:path';
import { installCloudPlugin } from './cloud-plugin.mjs';

export async function setupCloudPlugin(args, root, collectFiles) {
    const [command, mode, output] = args;
    const source = join(root, '.agents', 'skills');
    if (command === '--cloud-plugin' && args.length === 3 && mode === '--read' && /^[a-z0-9][a-z0-9-]*$/.test(output)) {
        const directory = join(source, output);
        const instructions = readFileSync(join(directory, 'SKILL.md'), 'utf8');
        process.stdout.write(directory + '\n' + instructions);
        return;
    }
    const exporting = args.length === 3 && mode === '--export' && output && !output.startsWith('-');
    if (command !== '--cloud-plugin' || (args.length !== 1 && !exporting)) {
        throw new Error('Usage: claude-dev-env --cloud-plugin [--read SKILL | --export NEW_DIRECTORY]');
    }
    const { name, version, license } = JSON.parse(readFileSync(join(root, 'package.json')));
    const files = collectFiles(source);
    const names = [];
    for (const file of files) {
        const parts = relative(source, file).split(sep);
        if (!lstatSync(file).isFile() || parts.some(part => part.startsWith('.') && part !== '.claude-plugin')) {
            throw new Error(`Unexpected skill file: ${file}`);
        }
        if (parts.length === 2 && parts[1] === 'SKILL.md') names.push(parts[0]);
    }
    if (!names.includes('cleanup') || !names.includes('target-sweep')) {
        throw new Error('Missing cleanup or target-sweep in the package.');
    }
    const folder = exporting ? resolve(output) : mkdtempSync(join(tmpdir(), 'cde-cloud-'));
    const plugin = exporting ? folder : join(folder, name);
    mkdirSync(plugin);
    try {
        mkdirSync(join(plugin, '.codex-plugin'));
        const manifest = {
            name, version, license, skills: './skills/',
            description: 'Claude Dev Environment skills for Codex',
            interface: { displayName: 'Claude Dev Environment', category: 'Developer Tools' },
        };
        writeFileSync(join(plugin, '.codex-plugin', 'plugin.json'), JSON.stringify(manifest, null, 2) + '\n');
        const destinations = files.map(file => join(plugin, 'skills', relative(source, file)));
        for (const directory of new Set(destinations.map(dirname))) mkdirSync(directory, { recursive: true });
        files.forEach((file, index) => copyFileSync(file, destinations[index]));
        if (exporting) {
            console.log(`Exported ${names.length} skills to ${plugin}. No account changes.`);
            return;
        }
        await installCloudPlugin(plugin, names);
        console.log(`Verified ${names.length} skills in the Codex account plugin and read cleanup and target-sweep.`);
        console.log('Check the hosted catalog in a new chat for claude-dev-env:cleanup and claude-dev-env:target-sweep.');
    } finally {
        if (!exporting) rmSync(folder, { recursive: true, force: true });
    }
}
