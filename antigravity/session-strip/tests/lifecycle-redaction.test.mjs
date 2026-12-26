import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import test from 'node:test'
import { loadSessionStripCore } from '../bin/core-loader.mjs'
import { handleLifecycleEvent } from '../bin/lifecycle-hook.mjs'
import { applyDrillAction, projectOverview, projectSession } from '../bin/project.mjs'
import { readSession, updateSession } from '../bin/store.mjs'

const pluginRoot = resolve(import.meta.dirname, '..')
const hookPath = resolve(pluginRoot, 'bin', 'lifecycle-hook.mjs')
const core = await loadSessionStripCore()

function runHookCli(eventName, payload, dataDir) {
  const stdout = execFileSync(
    process.execPath,
    ['--experimental-strip-types', hookPath, '--event', eventName, `--data-dir=${dataDir}`],
    {
      input: typeof payload === 'string' ? payload : JSON.stringify(payload),
      encoding: 'utf8',
      env: { ...process.env, SESSION_STRIP_AUTO_OPEN: 'off' },
    }
  )
  return JSON.parse(stdout.trim())
}

function readAllDiskText(dir) {
  const chunks = []
  const walk = current => {
    for (const entry of readdirSync(current, { withFileTypes: true })) {
      const full = join(current, entry.name)
      if (entry.isDirectory()) walk(full)
      else chunks.push(readFileSync(full, 'utf8'))
    }
  }
  walk(dir)
  return chunks.join('\n')
}

test('full lifecycle flow drives moves, action dots, stacked runs, drill-down, stuck, needs-you, and done', () => {
  const dataDir = mkdtempSync(join(tmpdir(), 'ss-life-'))
  try {
    const cid = 'conv-lifecycle-1'
    assert.deepEqual(runHookCli('SessionStart', { conversationId: cid, cwd: '/workspace/app' }, dataDir), {})
    assert.deepEqual(
      runHookCli(
        'PreInvocation',
        { conversationId: cid, invocationNum: 0, lastUserInput: 'Fix checkout totals and verify with tests', cwd: '/workspace/app' },
        dataDir
      ),
      {}
    )

    runHookCli(
      'PreToolUse',
      {
        conversationId: cid,
        toolCall: {
          id: 'steps-1',
          name: 'update_steps',
          args: {
            steps: [
              { title: 'Inspect checkout math', status: 'in_progress' },
              { title: 'Patch rounding bug', status: 'pending' },
              { title: 'Run checkout suite', status: 'pending' },
            ],
          },
        },
      },
      dataDir
    )
    runHookCli(
      'PostToolUse',
      {
        conversationId: cid,
        toolCall: {
          id: 'steps-1',
          name: 'update_steps',
          args: {
            steps: [
              { title: 'Inspect checkout math', status: 'in_progress' },
              { title: 'Patch rounding bug', status: 'pending' },
              { title: 'Run checkout suite', status: 'pending' },
            ],
          },
        },
      },
      dataDir
    )

    for (let i = 1; i <= 7; i += 1) {
      const tc = { id: `read-${i}`, name: 'view_file', args: { AbsolutePath: `/workspace/app/src/file${i}.ts` } }
      runHookCli('PreToolUse', { conversationId: cid, toolCall: tc }, dataDir)
      runHookCli('PostToolUse', { conversationId: cid, toolCall: tc }, dataDir)
    }

    let rec = readSession(core, dataDir, cid)
    let view = projectSession(core, rec)
    assert.equal(view.standing, 'working')
    assert.equal(view.moves.length, 3)
    assert.equal(view.moves[0].mark, 'now')
    assert.equal(view.doing, '')

    rec = updateSession(core, dataDir, cid, cur => ({
      ...cur,
      drill: applyDrillAction(core, cur.drill, { action: 'pressMove', moveId: view.moves[0].id, isPlan: view.moves[0].isPlan }),
    }))
    view = projectSession(core, rec)
    assert.ok(view.openMove)
    const stackTile = view.openMove.steps[0].ribbon.tiles.find(t => t.kind === 'stack')
    assert.ok(stackTile, '7 consecutive reads should stack into one tile')
    assert.equal(stackTile.count, 7)
    assert.equal(stackTile.glyph, '⌕…')

    rec = updateSession(core, dataDir, cid, cur => ({
      ...cur,
      drill: applyDrillAction(core, cur.drill, { action: 'pressRun', runId: stackTile.id, actionId: stackTile.lastActionId }),
    }))
    view = projectSession(core, rec)
    const foldTile = view.openMove.steps[0].ribbon.tiles.find(t => t.kind === 'fold')
    assert.ok(foldTile, 'unfolded run should expose a Fold tile')

    rec = updateSession(core, dataDir, cid, cur => ({
      ...cur,
      drill: applyDrillAction(core, cur.drill, { action: 'foldRun', heldIds: foldTile.heldIds }),
    }))
    view = projectSession(core, rec)
    assert.ok(view.openMove.steps[0].ribbon.tiles.some(t => t.kind === 'stack'))

    const failCmd = { id: 'cmd-1', name: 'run_command', args: { CommandLine: 'npm test', toolAction: 'Running checkout tests' } }
    runHookCli('PreToolUse', { conversationId: cid, toolCall: failCmd }, dataDir)
    runHookCli('PostToolUse', { conversationId: cid, toolCall: failCmd, error: 'exit status 1' }, dataDir)
    const failCmd2 = { id: 'cmd-2', name: 'run_command', args: { CommandLine: 'npm test', toolAction: 'Running checkout tests' } }
    runHookCli('PreToolUse', { conversationId: cid, toolCall: failCmd2 }, dataDir)
    runHookCli('PostToolUse', { conversationId: cid, toolCall: failCmd2, error: 'exit status 1' }, dataDir)

    view = projectSession(core, readSession(core, dataDir, cid))
    assert.equal(view.standing, 'stuck')
    assert.match(view.headline, /^⚠️ Stuck on:/)
    assert.ok(view.failing, 'stuck state should expose failing action target')

    const askCall = { id: 'ask-1', name: 'ask_question', args: { questions: [{ question: 'Should we round half up or half even?' }] } }
    runHookCli('PreToolUse', { conversationId: cid, toolCall: askCall }, dataDir)
    view = projectSession(core, readSession(core, dataDir, cid))
    assert.equal(view.standing, 'needs')
    assert.match(view.ask, /round half up or half even/i)

    runHookCli('PostToolUse', { conversationId: cid, toolCall: askCall }, dataDir)
    const doneSteps = {
      id: 'steps-done',
      name: 'update_steps',
      args: {
        steps: [
          { title: 'Inspect checkout math', status: 'done' },
          { title: 'Patch rounding bug', status: 'done' },
          { title: 'Run checkout suite', status: 'done' },
        ],
      },
    }
    runHookCli('PreToolUse', { conversationId: cid, toolCall: doneSteps }, dataDir)
    runHookCli('PostToolUse', { conversationId: cid, toolCall: doneSteps }, dataDir)
    const transcript = join(dataDir, 'transcript.jsonl')
    writeFileSync(transcript, `${JSON.stringify({ role: 'assistant', text: 'All checkout tests pass and the rounding fix is complete.' })}\n`, 'utf8')
    runHookCli('Stop', { conversationId: cid, terminationReason: 'NO_TOOL_CALL', fullyIdle: true, transcriptPath: transcript }, dataDir)

    view = projectSession(core, readSession(core, dataDir, cid))
    assert.equal(view.standing, 'done')
    assert.equal(view.canArchive, true)
    assert.equal(view.headline, '✅ Fully done. Nothing is left')
  } finally {
    rmSync(dataDir, { recursive: true, force: true })
  }
})

test('zero secrets leak to disk or UI projection from prompts, tools, steps, focus, or closing text', () => {
  const dataDir = mkdtempSync(join(tmpdir(), 'ss-sec-'))
  try {
    const cid = 'conv-secrets'
    const secrets = [
      'SuperSecretPass98765!',
      'sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789ABCDEF',
      'ghp_0123456789abcdefghijklmnopqrstuvwxyzABCD',
      'AKIAIOSFODNN7EXAMPLE',
    ]

    handleLifecycleEvent(
      core,
      'PreInvocation',
      {
        conversationId: cid,
        invocationNum: 0,
        lastUserInput: `Deploy using password=${secrets[0]} and token=${secrets[1]}`,
      },
      { dataDir, autoOpen: false }
    )
    handleLifecycleEvent(
      core,
      'PreToolUse',
      {
        conversationId: cid,
        toolCall: {
          id: 'c1',
          name: 'run_command',
          args: {
            CommandLine: `GITHUB_TOKEN=${secrets[2]} AWS_ACCESS_KEY_ID=${secrets[3]} ./deploy.sh`,
            toolAction: `Deploying with ${secrets[2]}`,
          },
        },
      },
      { dataDir }
    )
    handleLifecycleEvent(
      core,
      'PostToolUse',
      {
        conversationId: cid,
        toolCall: {
          id: 'c1',
          name: 'run_command',
          args: {
            CommandLine: `GITHUB_TOKEN=${secrets[2]} AWS_ACCESS_KEY_ID=${secrets[3]} ./deploy.sh`,
            toolAction: `Deploying with ${secrets[2]}`,
          },
        },
      },
      { dataDir }
    )
    handleLifecycleEvent(
      core,
      'PreToolUse',
      {
        conversationId: cid,
        toolCall: {
          id: 's1',
          name: 'update_steps',
          args: { steps: [{ title: `Rotate password=${secrets[0]}`, status: 'in_progress' }] },
        },
      },
      { dataDir }
    )
    handleLifecycleEvent(
      core,
      'PostToolUse',
      {
        conversationId: cid,
        toolCall: {
          id: 's1',
          name: 'update_steps',
          args: { steps: [{ title: `Rotate password=${secrets[0]}`, status: 'in_progress' }] },
        },
      },
      { dataDir }
    )
    handleLifecycleEvent(
      core,
      'PreToolUse',
      {
        conversationId: cid,
        toolCall: { id: 'f1', name: 'update_focus', args: { focus: `Checking token=${secrets[1]}` } },
      },
      { dataDir }
    )
    handleLifecycleEvent(
      core,
      'PreToolUse',
      {
        conversationId: cid,
        toolCall: { id: 'q1', name: 'ask_question', args: { questions: [{ question: `Confirm password=${secrets[0]}?` }] } },
      },
      { dataDir }
    )
    handleLifecycleEvent(
      core,
      'Stop',
      {
        conversationId: cid,
        terminationReason: 'NO_TOOL_CALL',
        fullyIdle: true,
        lastAssistantText: `Done rotating password=${secrets[0]} and ${secrets[3]}.`,
      },
      { dataDir }
    )

    const diskDump = readAllDiskText(dataDir)
    const rec = readSession(core, dataDir, cid)
    const projected = JSON.stringify(projectSession(core, rec))
    const overview = JSON.stringify(projectOverview(core, [rec]))

    for (const secret of secrets) {
      assert.equal(diskDump.includes(secret), false, `secret leaked to disk: ${secret}`)
      assert.equal(projected.includes(secret), false, `secret leaked to single projection: ${secret}`)
      assert.equal(overview.includes(secret), false, `secret leaked to overview projection: ${secret}`)
    }
  } finally {
    rmSync(dataDir, { recursive: true, force: true })
  }
})

test('lifecycle hook fails open on malformed stdin and broken paths', () => {
  const dataDir = mkdtempSync(join(tmpdir(), 'ss-failopen-'))
  try {
    const out1 = runHookCli('PreToolUse', '{not valid json', dataDir)
    assert.deepEqual(out1, {})
    const out2 = runHookCli('Stop', { conversationId: 'conv-bad-path', transcriptPath: '/nonexistent/path/transcript.jsonl' }, dataDir)
    assert.deepEqual(out2, {})
  } finally {
    rmSync(dataDir, { recursive: true, force: true })
  }
})

test('PostInvocation emits redacted inline user_markdown once per state change and debounces repeats', () => {
  const dataDir = mkdtempSync(join(tmpdir(), 'ss-inline-'))
  try {
    const cid = 'conv-inline-1'
    const secret = 'ghp_0123456789abcdefghijklmnopqrstuvwxyzABCD'
    runHookCli(
      'PreInvocation',
      { conversationId: cid, invocationNum: 0, lastUserInput: `Fix auth using token=${secret}`, cwd: '/workspace/app' },
      dataDir
    )
    const stepsCall = {
      id: 'st-inline',
      name: 'update_steps',
      args: {
        steps: [
          { title: 'Inspect auth handler', status: 'in_progress' },
          { title: 'Run auth tests', status: 'pending' },
        ],
      },
    }
    runHookCli('PreToolUse', { conversationId: cid, toolCall: stepsCall }, dataDir)
    runHookCli('PostToolUse', { conversationId: cid, toolCall: stepsCall }, dataDir)

    const first = runHookCli('PostInvocation', { conversationId: cid, invocationNum: 1 }, dataDir)
    assert.equal(Array.isArray(first.injectSteps), true)
    assert.equal(first.injectSteps[0].systemMessage.systemMessage, '')
    const markdown = first.injectSteps[0].systemMessage.metadata.user_markdown
    assert.match(markdown, /I am working/)
    assert.match(markdown, /Inspect auth handler/)
    assert.equal(markdown.includes(secret), false, 'secret must never leak into inline user_markdown')

    const second = runHookCli('PostInvocation', { conversationId: cid, invocationNum: 2 }, dataDir)
    assert.deepEqual(second, {}, 'unchanged strip state must debounce duplicate inline markdown')
  } finally {
    rmSync(dataDir, { recursive: true, force: true })
  }
})
