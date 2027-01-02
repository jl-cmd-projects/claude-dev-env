import { execFileSync } from 'node:child_process'
import { existsSync, lstatSync, mkdirSync, readFileSync, rmSync, rmdirSync, unlinkSync, writeFileSync } from 'node:fs'
import { stripTypeScriptTypes } from 'node:module'
import { homedir } from 'node:os'
import { join, resolve } from 'node:path'
import { renameSyncRetryingWhileBusy, uniqueTemporaryPath } from '../../packages/claude-dev-env/bin/git_hooks_installer.mjs'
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

function buildCore() {
  const exportsOf = {}
  const add = name => {
    if (exportsOf[name]) return ''
    const names = exportsOf[name] = []
    let needed = ''
    const source = readFileSync(join(repoRoot, 'packages', 'session-strip', 'hooks', `${name}.ts`), 'utf8')
    const body = stripTypeScriptTypes(source)
      .replace(/^import \{([^}]*)\} from '\.\/(\w+)(?:\.ts)?'/gm, (_, wanted, from) => {
        needed += add(from)
        const unknown = wanted.match(/\w+/g).find(word => !exportsOf[from].includes(word))
        if (unknown) throw new Error(`${name}.ts imports ${unknown}, which ${from}.ts does not export`)
        return `const {${wanted}} = $${from};`
      })
      .replace(/^export ((?:const|function|async function|class) (\w+))/gm, (_, declaration, exported) => {
        names.push(exported)
        return declaration
      })
    if (!names.length) throw new Error(`${name}.ts exports nothing`)
    return `${needed}const $${name} = (() => {\n${body}\nreturn { ${names} }\n})()\n`
  }
  return `${CORE_MODULES.map(add).join('')}export { ${CORE_MODULES.map(name => `$${name} as ${name}`)} }\n`
}

function swapIn(rel, content) {
  const target = join(targetDir, rel)
  const staged = uniqueTemporaryPath(target)
  try {
    writeFileSync(staged, content)
    renameSyncRetryingWhileBusy(staged, target)
  } finally {
    rmSync(staged, { force: true })
  }
}

async function copyBundle() {
  const core = buildCore()
  await import(`data:text/javascript;base64,${Buffer.from(core).toString('base64')}`)
  if (statOf(targetDir)?.isSymbolicLink()) removeTarget(targetDir)
  mkdirSync(join(targetDir, 'bin'), { recursive: true })
  swapIn('core.mjs', core)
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
  for (const rel of [...FILES, 'mcp_config.json', 'core.mjs']) {
    if (!existsSync(join(targetDir, rel))) fail(`missing ${rel} in ${targetDir}`)
  }
  if (readFileSync(join(targetDir, 'core.mjs'), 'utf8') !== buildCore()) fail(`core.mjs in ${targetDir} does not match ${repoRoot}. Re-run the plugin installer.`)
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
