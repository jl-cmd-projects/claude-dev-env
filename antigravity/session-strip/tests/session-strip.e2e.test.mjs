import assert from 'node:assert/strict'
import { execFileSync, spawn, spawnSync } from 'node:child_process'
import { once } from 'node:events'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { createInterface } from 'node:readline'
import test from 'node:test'
import { pathToFileURL } from 'node:url'
import { loadSessionStripCore } from '../bin/core-loader.mjs'
import { handleLifecycleEvent } from '../bin/lifecycle-hook.mjs'

const pluginRoot = resolve(import.meta.dirname, '..')
const serverPath = resolve(pluginRoot, 'bin', 'server.mjs')
const installPath = resolve(pluginRoot, 'install.mjs')
const core = await loadSessionStripCore()

function startServer(dataDir) {
  const proc = spawn(process.execPath, ['--experimental-strip-types', serverPath, `--data-dir=${dataDir}`], {
    stdio: ['pipe', 'pipe', 'pipe'],
  })
  const pending = new Map()
  let seq = 1
  const rl = createInterface({ input: proc.stdout }).on('line', line => {
    const msg = JSON.parse(line)
    if (pending.has(msg.id)) {
      pending.get(msg.id)(msg)
      pending.delete(msg.id)
    }
  })
  const call = (method, params = {}) =>
    new Promise(res => {
      pending.set(seq, res)
      proc.stdin.write(`${JSON.stringify({ jsonrpc: '2.0', id: seq++, method, params })}\n`)
    })
  return {
    call,
    close: () => {
      rl.close()
      proc.kill()
    },
  }
}

test('MCP server exposes SEP-1865 UI resource, persists interactive drill state across restarts, and supports archive/restore', async () => {
  const dataDir = mkdtempSync(join(tmpdir(), 'ss-mcp-'))
  try {
    const cid = 'conv-mcp-1'
    handleLifecycleEvent(core, 'PreInvocation', { conversationId: cid, invocationNum: 0, lastUserInput: 'Build search filter and test it' }, { dataDir, autoOpen: false })
    const stepsCall = {
      id: 'st-1',
      name: 'update_steps',
      args: {
        steps: [
          { title: 'Read search handler', status: 'done' },
          { title: 'Add filter option', status: 'in_progress' },
        ],
      },
    }
    handleLifecycleEvent(core, 'PreToolUse', { conversationId: cid, toolCall: stepsCall }, { dataDir })
    handleLifecycleEvent(core, 'PostToolUse', { conversationId: cid, toolCall: stepsCall }, { dataDir })
    for (let i = 1; i <= 2; i += 1) {
      const tc = { id: `edit-${i}`, name: 'replace_file_content', args: { TargetFile: `/repo/src/search${i}.ts` } }
      handleLifecycleEvent(core, 'PreToolUse', { conversationId: cid, toolCall: tc }, { dataDir })
      handleLifecycleEvent(core, 'PostToolUse', { conversationId: cid, toolCall: tc }, { dataDir })
    }

    let srv = startServer(dataDir)
    try {
      const init = await srv.call('initialize', { protocolVersion: '2025-03-26' })
      assert.equal(init.result.serverInfo.name, 'session-strip')

      const tools = await srv.call('tools/list')
      const openStrip = tools.result.tools.find(t => t.name === 'open_strip')
      assert.equal(openStrip._meta.ui.resourceUri, 'ui://session-strip/strip.html')
      assert.equal(openStrip._meta['com.google.antigravity/ui'].entrypoints.length, 2)
      assert.equal(openStrip._meta['com.google.antigravity/ui'].entrypoints[0].tabKey, 'resourceUri')

      const resList = await srv.call('resources/list')
      assert.equal(resList.result.resources[0].mimeType, 'text/html;profile=mcp-app')
      const resRead = await srv.call('resources/read', { uri: 'ui://session-strip/strip.html' })
      assert.match(resRead.result.contents[0].text, /protocolVersion:\s*'2026-01-26'/)

      const opened = await srv.call('tools/call', { name: 'open_strip', arguments: { conversationId: cid } })
      const sc = opened.result.structuredContent
      assert.equal(sc.ok, true)
      assert.equal(sc.current.standing, 'working')
      assert.ok(sc.current.moves.length >= 1)

      const firstMove = sc.current.moves[0]
      const moved = await srv.call('tools/call', {
        name: 'session_strip_action',
        arguments: { conversationId: cid, action: 'pressMove', moveId: firstMove.id, isPlan: firstMove.isPlan },
      })
      assert.equal(moved.result.structuredContent.current.openMove.id, firstMove.id)

      await srv.call('tools/call', { name: 'session_strip_action', arguments: { conversationId: cid, action: 'setViewMode', viewMode: 'overview' } })
    } finally {
      srv.close()
    }

    srv = startServer(dataDir)
    try {
      const reloaded = await srv.call('tools/call', { name: 'session_strip_state', arguments: { conversationId: cid } })
      const sc = reloaded.result.structuredContent
      assert.equal(sc.viewMode, 'overview', 'viewMode must survive server/view reload')
      assert.ok(sc.current.openMove, 'open move drill state must survive server/view reload')
      assert.equal(sc.overview.length, 1)

      const doneSteps = {
        id: 'st-2',
        name: 'update_steps',
        args: {
          steps: [
            { title: 'Read search handler', status: 'done' },
            { title: 'Add filter option', status: 'done' },
          ],
        },
      }
      handleLifecycleEvent(core, 'PreToolUse', { conversationId: cid, toolCall: doneSteps }, { dataDir })
      handleLifecycleEvent(core, 'PostToolUse', { conversationId: cid, toolCall: doneSteps }, { dataDir })
      handleLifecycleEvent(core, 'Stop', { conversationId: cid, terminationReason: 'NO_TOOL_CALL', fullyIdle: true, lastAssistantText: 'Finished adding the filter option.' }, { dataDir })

      const archived = await srv.call('tools/call', { name: 'session_strip_archive', arguments: { conversationId: cid, restore: false } })
      assert.equal(archived.result.structuredContent.current.archived, true)
      assert.equal(archived.result.structuredContent.current.canArchive, false)

      const restored = await srv.call('tools/call', { name: 'session_strip_archive', arguments: { conversationId: cid, restore: true } })
      assert.equal(restored.result.structuredContent.current.archived, false)
      assert.equal(restored.result.structuredContent.current.canArchive, true)
    } finally {
      srv.close()
    }
  } finally {
    rmSync(dataDir, { recursive: true, force: true })
  }
})

test('installer copies a directory, passes --check, leaves sibling plugins untouched, and cleanly uninstalls', async () => {
  const pluginsRoot = mkdtempSync(join(tmpdir(), 'ss-plugins-'))
  try {
    const siblingDir = join(pluginsRoot, 'mod-deck')
    mkdirSync(siblingDir, { recursive: true })
    writeFileSync(join(siblingDir, 'plugin.json'), '{"name":"mod-deck"}\n', 'utf8')

    const targetDir = join(pluginsRoot, 'session-strip')
    execFileSync(process.execPath, [installPath, `--target=${targetDir}`, '--no-live'], { encoding: 'utf8' })
    assert.equal(existsSync(join(targetDir, 'plugin.json')), true)
    assert.equal(existsSync(join(targetDir, 'hooks.json')), true)
    assert.equal(existsSync(join(targetDir, 'strip.html')), true)
    const mcp = JSON.parse(readFileSync(join(targetDir, 'mcp_config.json'), 'utf8'))
    assert.ok(mcp.mcpServers.strip.args.some(arg => arg.startsWith('--repo-root=')))

    const checked = JSON.parse(execFileSync(process.execPath, [installPath, `--target=${targetDir}`, '--check', '--no-live'], { encoding: 'utf8' }))
    assert.equal(checked.ok, true)

    const dataDir = join(pluginsRoot, 'data')
    const input = JSON.stringify({ conversationId: 'installed', toolCall: { id: 'c-1', name: 'run_command', args: { CommandLine: 'ls src', toolSummary: 'List the sources' } } })
    execFileSync(process.execPath, [join(targetDir, 'bin', 'lifecycle-hook.mjs'), '--event', 'PreToolUse', `--data-dir=${dataDir}`, `--repo-root=${join(pluginsRoot, 'no-checkout-here')}`], { input })
    const saved = JSON.parse(readFileSync(join(dataDir, 'sessions', 'installed.json'), 'utf8'))
    assert.equal(saved.journal.actions[0].label, 'List the sources', 'the installed hook must run on its built core, without the TypeScript source')

    const runInstaller = (...extra) => spawnSync(process.execPath, [installPath, `--target=${targetDir}`, '--no-live', ...extra], { encoding: 'utf8' })
    const coreState = () => [readdirSync(targetDir), readFileSync(join(targetDir, 'core.mjs'), 'utf8')]
    const installed = coreState()
    const brokenRoot = `--repo-root=${join(pluginsRoot, 'broken-checkout')}`
    const brokenHooks = join(pluginsRoot, 'broken-checkout', 'packages', 'session-strip', 'hooks')
    const sourceHooks = join(pluginRoot, '..', '..', 'packages', 'session-strip', 'hooks')
    mkdirSync(brokenHooks, { recursive: true })
    const assertRefused = reason => {
      assert.deepEqual([runInstaller(brokenRoot).status, runInstaller(brokenRoot, '--check').status], [1, 1], reason)
      assert.deepEqual(coreState(), installed, `${reason} must leave the working core active`)
    }
    assertRefused('an empty source folder')
    for (const name of readdirSync(sourceHooks).filter(name => name.endsWith('.ts') && name !== 'journal.ts')) {
      writeFileSync(join(brokenHooks, name), readFileSync(join(sourceHooks, name)))
    }
    assertRefused('a missing module')
    writeFileSync(join(brokenHooks, 'journal.ts'), 'enum Unstrippable { A }\n', 'utf8')
    assertRefused('a module that cannot be built')

    writeFileSync(join(targetDir, 'core.mjs'), 'export {}\n', 'utf8')
    assert.match(runInstaller('--check').stderr, /^FAIL: core\.mjs .* does not match/m)
    const installer = spawn(process.execPath, [installPath, `--target=${targetDir}`, '--no-live'], { stdio: 'ignore' })
    let active = 'export {}\n'
    for (const deadline = Date.now() + 10_000; active === 'export {}\n' && Date.now() < deadline;) active = readFileSync(join(targetDir, 'core.mjs'), 'utf8')
    assert.equal(active, installed[1], 'the core must go from the earlier build to the whole new one, and never be missing')
    await once(installer, 'close')
    assert.deepEqual([runInstaller().status, runInstaller('--check').status], [0, 0])
    assert.deepEqual(coreState(), installed, 'a repeat install must restore the same core and leave nothing staged')

    const slowRename = join(pluginsRoot, 'slow-rename.mjs')
    writeFileSync(slowRename, `import fs from 'node:fs'
import { syncBuiltinESMExports } from 'node:module'
const rename = fs.renameSync
fs.renameSync = (...paths) => {
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 30)
  rename(...paths)
}
syncBuiltinESMExports()
`, 'utf8')
    const overlapping = Array.from({ length: 4 }, () => spawn(process.execPath, ['--import', pathToFileURL(slowRename).href, installPath, `--target=${targetDir}`, '--no-live'], { stdio: 'ignore' }))
    const exits = await Promise.all(overlapping.map(each => once(each, 'close')))
    assert.deepEqual(exits.map(([code]) => code), overlapping.map(() => 0), 'installs that overlap must all finish')
    assert.deepEqual(coreState(), installed, 'overlapping installs must leave one whole build and nothing staged')

    const uninstalled = JSON.parse(execFileSync(process.execPath, [installPath, `--target=${targetDir}`, '--uninstall'], { encoding: 'utf8' }))
    assert.equal(uninstalled.uninstalled, true)
    assert.equal(existsSync(targetDir), false)
    assert.equal(existsSync(join(siblingDir, 'plugin.json')), true, 'sibling plugin mod-deck must remain untouched')
  } finally {
    rmSync(pluginsRoot, { recursive: true, force: true })
  }
})
