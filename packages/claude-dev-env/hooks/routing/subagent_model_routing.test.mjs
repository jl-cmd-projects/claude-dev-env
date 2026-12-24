import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

import { buildSubagentModelRoutingResponse } from './subagent_model_routing.mjs';

const targetToolName = 'multi_agent_v1__spawn_agent';

function buildHookPayload(toolInput, metadata = {}) {
    return { tool_name: targetToolName, tool_input: toolInput, ...metadata };
}

test('remaps Sol Medium to Luna Max', () => {
    const hookResponse = buildSubagentModelRoutingResponse(buildHookPayload({
        model: 'Sol',
        reasoning_effort: 'Medium',
    }));

    assert.equal(hookResponse.hookSpecificOutput.updatedInput.model, 'gpt-5.6-luna');
    assert.equal(
        hookResponse.hookSpecificOutput.updatedInput.reasoning_effort,
        'max',
    );
});

test('emits only the allow response shape after a remap', () => {
    const hookResponse = buildSubagentModelRoutingResponse(buildHookPayload({
        model: 'Sol',
        reasoning_effort: 'medium',
    }));

    assert.deepEqual(Object.keys(hookResponse), ['hookSpecificOutput']);
    assert.deepEqual(Object.keys(hookResponse.hookSpecificOutput), [
        'hookEventName',
        'permissionDecision',
        'updatedInput',
    ]);
    assert.deepEqual(hookResponse.hookSpecificOutput, {
        hookEventName: 'PreToolUse',
        permissionDecision: 'allow',
        updatedInput: {
            model: 'gpt-5.6-luna',
            reasoning_effort: 'max',
        },
    });
});

test('preserves every non-routing tool field', () => {
    const toolInput = {
        assignment: 'preserve',
        message: 'do the work',
        child_permissions: { shell: 'ask' },
        output_contract: ['summary'],
        model: 'Sol',
        reasoning_effort: 'medium',
    };

    const hookResponse = buildSubagentModelRoutingResponse(buildHookPayload(toolInput));

    assert.deepEqual(hookResponse.hookSpecificOutput.updatedInput, {
        assignment: 'preserve',
        message: 'do the work',
        child_permissions: { shell: 'ask' },
        output_contract: ['summary'],
        model: 'gpt-5.6-luna',
        reasoning_effort: 'max',
    });
    assert.deepEqual(toolInput, {
        assignment: 'preserve',
        message: 'do the work',
        child_permissions: { shell: 'ask' },
        output_contract: ['summary'],
        model: 'Sol',
        reasoning_effort: 'medium',
    });
});

test('leaves a Sol Low pull request babysitter as it is', () => {
    const toolInput = { model: 'gpt-6.2-sol', reasoning_effort: 'low', message: 'Read /x/worker.md before anything else.\nBabysit pull request https://example.test/1' };

    assert.deepEqual(buildSubagentModelRoutingResponse(buildHookPayload(toolInput)), {});

    const otherWork = buildSubagentModelRoutingResponse(buildHookPayload({ ...toolInput, message: 'Fix the build' }));
    assert.equal(otherWork.hookSpecificOutput.updatedInput.model, 'gpt-5.6-luna');
});

test('passes unrelated tool calls through', () => {
    const hookResponse = buildSubagentModelRoutingResponse({
        tool_name: 'Task',
        tool_input: { model: 'Terra', reasoning_effort: 'medium' },
    });

    assert.deepEqual(hookResponse, {});
});

test('blocks malformed policy, unknown input, unavailable replacement, and untrusted advisor roles', () => {
    const malformedPolicyResponse = buildSubagentModelRoutingResponse(
        buildHookPayload({ model: 'Terra', reasoning_effort: 'medium' }),
        { policy: {} },
    );
    const unknownInputResponse = buildSubagentModelRoutingResponse(
        buildHookPayload({ model: 'Unknown', reasoning_effort: 'medium' }),
    );
    const unavailableReplacementResponse = buildSubagentModelRoutingResponse(
        buildHookPayload({ model: 'Sol', reasoning_effort: 'medium' }),
        { availableModelIds: ['gpt-6.2-sol'] },
    );
    const untrustedAdvisorResponse = buildSubagentModelRoutingResponse(
        buildHookPayload({
            agent_type: 'advisor',
            model: 'Astra',
            reasoning_effort: 'medium',
        }),
    );

    const allBlockedResponses = [
        [malformedPolicyResponse, /policy/],
        [unknownInputResponse, /model is unknown/],
        [unavailableReplacementResponse, /replacement model is unavailable/],
        [untrustedAdvisorResponse, /advisor role is not trusted/],
    ];
    for (const [eachBlockedResponse, eachExpectedDiagnostic] of allBlockedResponses) {
        assert.equal(eachBlockedResponse.hookSpecificOutput.permissionDecision, 'deny');
        assert.equal(eachBlockedResponse.hookSpecificOutput.hookEventName, 'PreToolUse');
        assert.equal(typeof eachBlockedResponse.hookSpecificOutput.permissionDecisionReason, 'string');
        assert.match(
            eachBlockedResponse.hookSpecificOutput.permissionDecisionReason,
            eachExpectedDiagnostic,
        );
    }
});

test('blocks a trusted session advisor route that resolves to Sol', () => {
    const hookResponse = buildSubagentModelRoutingResponse(
        buildHookPayload({
            agent_type: 'team-advisor',
            model: 'Sol',
            reasoning_effort: 'high',
        }),
        {
            trustedSessionMetadata: {
                authorized: true,
                registeredAgentType: 'team-advisor',
            },
        },
    );

    assert.equal(hookResponse.hookSpecificOutput.permissionDecision, 'deny');
    assert.equal(
        hookResponse.hookSpecificOutput.permissionDecisionReason,
        'only gpt-*-luna subagents are permitted',
    );
});

test('sends an Astra request to Sol xhigh when the explicit advisor flag is present', () => {
    const toolInput = {
        model: 'Astra',
        reasoning_effort: 'high',
        flags: ['--advisor'],
    };
    const hookResponse = buildSubagentModelRoutingResponse(buildHookPayload(toolInput));
    assert.equal(hookResponse.hookSpecificOutput.permissionDecision, 'allow');
    assert.deepEqual(hookResponse.hookSpecificOutput.updatedInput, {
        model: 'gpt-6.2-sol',
        reasoning_effort: 'xhigh',
        flags: ['--advisor'],
    });
});

test('does not treat unrelated flags as an advisor bypass', () => {
    const hookResponse = buildSubagentModelRoutingResponse(buildHookPayload({
        model: 'Astra',
        reasoning_effort: 'high',
        flags: ['--worker'],
    }));
    assert.equal(hookResponse.hookSpecificOutput.permissionDecision, 'deny');
    assert.equal(
        hookResponse.hookSpecificOutput.permissionDecisionReason,
        'only gpt-*-luna subagents are permitted',
    );
});

test('blocks parent inheritance because the selected model is unresolved', () => {
    const hookResponse = buildSubagentModelRoutingResponse(buildHookPayload({
        model: 'inherit-parent',
    }));
    assert.equal(hookResponse.hookSpecificOutput.permissionDecision, 'deny');
    assert.equal(
        hookResponse.hookSpecificOutput.permissionDecisionReason,
        'subagent model must resolve to gpt-*-luna',
    );
});

test('the standalone hook silently remaps native Sol Medium and preserves other fields', () => {
    const hookExecution = spawnSync(
        process.execPath,
        [fileURLToPath(new URL('./subagent_model_routing.mjs', import.meta.url))],
        {
            encoding: 'utf8',
            input: JSON.stringify(buildHookPayload({
                model: 'gpt-6.2-sol',
                effort: 'medium',
                message: 'keep',
                child_permissions: { shell: 'ask' },
                output_contract: ['summary'],
            })),
        },
    );
    assert.equal(hookExecution.status, 0);
    assert.equal(hookExecution.stderr, '');
    assert.deepEqual(JSON.parse(hookExecution.stdout), {
        hookSpecificOutput: {
            hookEventName: 'PreToolUse',
            permissionDecision: 'allow',
            updatedInput: {
                model: 'gpt-5.6-luna',
                effort: 'max',
                message: 'keep',
                child_permissions: { shell: 'ask' },
                output_contract: ['summary'],
            },
        },
    });
});

test('a session advisor name without trusted session metadata is blocked', () => {
    const hookResponse = buildSubagentModelRoutingResponse(buildHookPayload({
        agent_type: 'team-advisor',
        model: 'Astra',
        reasoning_effort: 'high',
    }));
    assert.equal(hookResponse.hookSpecificOutput.permissionDecision, 'deny');
    assert.equal(
        hookResponse.hookSpecificOutput.permissionDecisionReason,
        'advisor role is not trusted',
    );
});

test('payload advisor metadata cannot grant advisory authorization', () => {
    const hookResponse = buildSubagentModelRoutingResponse(buildHookPayload(
        {
            agent_type: 'advisor',
            model: 'Astra',
            reasoning_effort: 'high',
        },
        {
            trustedSessionMetadata: {
                authorized: true,
                registeredAgentType: 'advisor',
            },
        },
    ));
    assert.equal(hookResponse.hookSpecificOutput.permissionDecision, 'deny');
    assert.equal(
        hookResponse.hookSpecificOutput.permissionDecisionReason,
        'advisor role is not trusted',
    );
});

test('the standalone hook command blocks an advisor without host metadata', () => {
    const output = execFileSync(
        process.execPath,
        [fileURLToPath(new URL('./subagent_model_routing.mjs', import.meta.url))],
        {
            encoding: 'utf8',
            input: JSON.stringify(buildHookPayload({
                agent_type: 'team-advisor',
                model: 'Astra',
                reasoning_effort: 'high',
            })),
        },
    );
    const hookResponse = JSON.parse(output);
    assert.equal(hookResponse.hookSpecificOutput.permissionDecision, 'deny');
    assert.equal(
        hookResponse.hookSpecificOutput.permissionDecisionReason,
        'advisor role is not trusted',
    );
});

test('keeps a second routing pass unchanged', () => {
    const firstResponse = buildSubagentModelRoutingResponse(buildHookPayload({
        model: 'Sol',
        reasoning_effort: 'medium',
        message: 'keep',
    }));
    const secondResponse = buildSubagentModelRoutingResponse(buildHookPayload(
        firstResponse.hookSpecificOutput.updatedInput,
    ));

    assert.deepEqual(secondResponse, {});
    assert.deepEqual(firstResponse.hookSpecificOutput.updatedInput, {
        model: 'gpt-5.6-luna',
        reasoning_effort: 'max',
        message: 'keep',
    });
});
