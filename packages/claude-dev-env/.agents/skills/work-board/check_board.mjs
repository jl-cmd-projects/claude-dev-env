#!/usr/bin/env node
import { readFileSync, realpathSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { loadBoardCore } from './board_core.mjs';

export function checkBoard(board, now_ms = Date.now()) {
    const core = loadBoardCore();
    const all_problems = core.validate(board, now_ms);
    if (all_problems.length) return { is_valid: false, lines: all_problems.map(problem => `${problem.message} (${problem.where})`) };
    const board_view = core.view(board, now_ms);
    const counts = board_view.counts;
    return { is_valid: true, lines: [`${board_view.status}: ${counts.needs_you} need you, ${counts.silent} gone quiet, ${counts.working} working, ${counts.channels} channels`] };
}

if (process.argv[1] && realpathSync(process.argv[1]) === realpathSync(fileURLToPath(import.meta.url))) {
    try {
        if (!process.argv[2]) throw new Error('usage: check_board.mjs board.json');
        const result = checkBoard(JSON.parse(readFileSync(process.argv[2], 'utf8')));
        (result.is_valid ? process.stdout : process.stderr).write(`${result.lines.join('\n')}\n`);
        process.exitCode = result.is_valid ? 0 : 1;
    } catch (error) {
        process.stderr.write(`${error.message}\n`);
        process.exitCode = 1;
    }
}
