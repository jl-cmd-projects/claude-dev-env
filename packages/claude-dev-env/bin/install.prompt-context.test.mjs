import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { readFileSync } from 'node:fs';

import { mergeHooksIntoSettings } from './install.mjs';

test('reinstall drops the retired style reminder and keeps one skill reminder hook', () => {
    const hooksConfig = JSON.parse(readFileSync(new URL('../hooks/hooks.json', import.meta.url), 'utf8'));
    const userCommand = 'python C:/Users/example/hooks/user_hook.py';
    const settings = {
        hooks: {
            UserPromptSubmit: [
                {
                    matcher: '',
                    hooks: [
                        { type: 'command', command: userCommand },
                        {
                            type: 'command',
                            command: 'python C:/Users/example/.claude/hooks/session/style_reminder_prompt.py',
                        },
                        {
                            type: 'command',
                            command: 'python C:/Users/example/.claude/hooks/session/style_reminder_prompt.py --include-skill-reminder',
                        },
                        {
                            type: 'command',
                            command: 'python C:/Users/example/.claude/hooks/session/skill_loaded_reminder.py',
                        },
                    ],
                },
            ],
        },
    };

    mergeHooksIntoSettings(settings, hooksConfig, 'C:/Users/example/.claude', 'python');

    const userPromptHooks = settings.hooks.UserPromptSubmit.flatMap(eachGroup => eachGroup.hooks);
    assert.equal(userPromptHooks.length, 11);
    assert.equal(userPromptHooks[0].command, userCommand);
    assert.match(userPromptHooks[1].command, /blocking\/chosen_account_gate\.py$/);
    assert.match(userPromptHooks[2].command, /session\/skill_loaded_reminder\.py$/);
    assert.match(userPromptHooks[3].command, /lifecycle\/nested_project_hooks\.py$/);
    assert.match(userPromptHooks[4].command, /session\/tracking_nudge\.py$/);
    assert.match(userPromptHooks[5].command, /session\/plugin_change_warning\.py$/);
    assert.match(userPromptHooks[6].command, /blocking\/turn_review_gate\.py$/);
    assert.match(userPromptHooks[7].command, /session\/background_silence_prompt\.py$/);
    assert.match(userPromptHooks[8].command, /session\/closing_question_gate_bypass\.py$/);
    assert.match(userPromptHooks[9].command, /session\/child_session_logs_prompt\.py$/);
    assert.match(userPromptHooks[10].command, /session\/smallest_change_note\.py$/);
    assert.ok(userPromptHooks.every(eachHook => !eachHook.command.includes('style_reminder_prompt')));

    const firstMerge = JSON.stringify(settings);
    mergeHooksIntoSettings(settings, hooksConfig, 'C:/Users/example/.claude', 'python');
    assert.equal(JSON.stringify(settings), firstMerge);
});
