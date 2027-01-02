import { execFileSync } from 'node:child_process'
import { existsSync, lstatSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, renameSync, rmSync, rmdirSync, unlinkSync, writeFileSync } from 'node:fs'
import { stripTypeScriptTypes } from 'node:module'
import { homedir } from 'node:os'
import { basename, join, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { CORE_MODULES } from './bin/core-loader.mjs'

const FILES = [
  'plugin.json',
  'hooks.json',
  'strip.html',
  'bin/core-loader.mjs',
  'bin/store.mjs',
  'bin/lifecycle-hook.mjs',
  'bin/project.mjs',
  'bin/server.mjs',
]

const args = process.argv.slice(2)
const opt = name => args.find(a => a.startsWith(`${name}=`))?.slice(name.length + 1)

const repoRoot = resolve(opt('--repo-root') || resolve(import.meta.dirname, '..', '..'))
const srcDir = resolve(import.meta.dirname)
const targetDir = resolve(opt('--target') || join(homedir(), '.gemini', 'config', 'plugins', 'session-strip'))
const checkOnly = args.includes('--check')
const uninstall = args.includes('--uninstall')
const skipLive = args.includes('--no-live')

const statOf = dir => lstatSync(dir, { throwIfNoEntry: false })

function removeTarget(dir) {
  const st = statOf(dir)
  if (!st) return false
  if (st.isSymbolicLink()) {
    if (process.platform === 'win32') {
      try { rmdirSync(dir) } catch { unlinkSync(dir) }
    } else {
      unlinkSync(dir)
    }
    return true
  }
  rmSync(dir, { recursive: true, force: true })
  return true
}

function buildCoreFiles() {
  const dir = join(repoRoot, 'packages', 'session-strip', 'hooks')
  return readdirSync(dir).filter(file => /^[\w-]+\.ts$/.test(file)).map(file => [
    file.replace(/ts$/, 'mjs'),
    stripTypeScriptTypes(readFileSync(join(dir, file), 'utf8')).replace(/from '\.\/([\w-]+)(?:\.ts)?'/g, "from './$1.mjs'"),
  ])
}

const activeCore = () => {
  const entry = join(targetDir, 'core.mjs')
  return existsSync(entry) ? readFileSync(entry, 'utf8').match(/core-\w+/)?.[0] : undefined
}

async function publishCore(coreFiles) {
  const previous = activeCore()
  const buildDir = mkdtempSync(join(targetDir, 'core-'))
  const build = basename(buildDir)
  const entry = `${buildDir}.mjs`
  try {
    for (const [name, script] of coreFiles) writeFileSync(join(buildDir, name), script, 'utf8')
    writeFileSync(entry, CORE_MODULES.map(name => `export * as ${name} from './${build}/${name}.mjs'\n`).join(''), 'utf8')
    await import(pathToFileURL(entry).href)
    renameSync(entry, join(targetDir, 'core.mjs'))
  } catch (error) {
    for (const path of [entry, buildDir]) rmSync(path, { recursive: true, force: true })
    throw error
  }
  for (const name of readdirSync(targetDir)) {
    if (/^core-/.test(name) && name !== build && name !== previous) rmSync(join(targetDir, name), { recursive: true, force: true })
  }
}

function swapIn(rel, content) {
  const staged = join(targetDir, `${rel}.staged`)
  writeFileSync(staged, content)
  renameSync(staged, join(targetDir, rel))
}

async function copyBundle() {
  const coreFiles = buildCoreFiles()
  if (statOf(targetDir)?.isSymbolicLink()) removeTarget(targetDir)
  mkdirSync(join(targetDir, 'bin'), { recursive: true })
  await publishCore(coreFiles)
  for (const rel of FILES) swapIn(rel, readFileSync(join(srcDir, rel)))
  const mcp = JSON.parse(readFileSync(join(srcDir, 'mcp_config.json'), 'utf8'))
  mcp.mcpServers.strip.args = [
    ...mcp.mcpServers.strip.args.filter(a => !a.startsWith('--repo-root=')),
    `--repo-root=${repoRoot.replaceAll('\\', '/')}`,
  ]
  swapIn('mcp_config.json', `${JSON.stringify(mcp, null, 2)}\n`)
}

async function checkLiveServer() {
  const { ANTIGRAVITY_LS_ADDRESS: addr, ANTIGRAVITY_CSRF_TOKEN: csrf } = process.env
  if (!addr || !csrf || skipLive) return { checked: false, loaded: false, plugins: [] }
  const rpc = (endpoint, body = {}) =>
    fetch(`http://${addr}/exa.language_server_pb.LanguageServerService/${endpoint}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'x-codeium-csrf-token': csrf },
      body: JSON.stringify(body),
    })
  if (!checkOnly && !uninstall) await rpc('RefreshMcpServers', { serverName: 'session-strip_strip' })
  const res = await rpc('GetAllPlugins')
  if (!res.ok) throw new Error(`GetAllPlugins HTTP ${res.status}`)
  const plugins = ((await res.json()).plugins ?? []).map(p => ({
    name: p?.name,
    mcp: (p?.mcpServers ?? []).map(m => m?.serverName),
  }))
  return {
    checked: true,
    loaded: plugins.some(p => p.name === 'session-strip' && p.mcp.includes('session-strip_strip')),
    plugins: plugins.map(p => p.name),
  }
}

if (uninstall) {
  const removed = removeTarget(targetDir)
  console.log(JSON.stringify({ ok: true, uninstalled: true, removed, targetDir }))
  process.exit(0)
}

const initial = statOf(targetDir)
if (checkOnly) {
  const fail = msg => { console.error(`FAIL: ${msg}`); process.exit(1) }
  if (!initial) fail(`${targetDir} does not exist. Run the plugin installer first.`)
  if (initial.isSymbolicLink()) fail(`${targetDir} is a symlink. Re-run the plugin installer to copy a directory.`)
  for (const rel of [...FILES, 'mcp_config.json']) {
    if (!existsSync(join(targetDir, rel))) fail(`missing ${rel} in ${targetDir}`)
  }
  const coreDir = join(targetDir, activeCore() ?? 'core.mjs')
  const coreFiles = new Map(buildCoreFiles())
  for (const name of new Set([...CORE_MODULES.map(module => `${module}.mjs`), ...coreFiles.keys()])) {
    const file = join(coreDir, name)
    if (!existsSync(file) || readFileSync(file, 'utf8') !== coreFiles.get(name)) fail(`core ${name} in ${targetDir} does not match ${repoRoot}. Re-run the plugin installer.`)
  }
  const live = await checkLiveServer()
  if (live.checked && !live.loaded) fail(`Antigravity GetAllPlugins did not load session-strip (session-strip_strip). Saw: ${live.plugins.join(', ')}`)
  console.log(JSON.stringify({ ok: true, targetDir, liveChecked: live.checked, liveLoaded: live.loaded }))
  process.exit(0)
}

await copyBundle()
const agy = process.platform === 'win32'
  ? (process.env.LOCALAPPDATA ? join(process.env.LOCALAPPDATA, 'agy', 'bin', 'agy.EXE') : join(homedir(), 'AppData', 'Local', 'agy', 'bin', 'agy.EXE'))
  : 'agy'
if (existsSync(agy) || process.platform !== 'win32') {
  try {
    execFileSync(agy, ['plugin', 'validate', targetDir, '--json'], { stdio: 'inherit' })
  } catch (error) {
    if (error?.code !== 'ENOENT') throw error
  }
}
const live = await checkLiveServer()
console.log(JSON.stringify({ ok: true, targetDir, repoRoot, liveChecked: live.checked, liveLoaded: live.loaded }))
