import { existsSync, readFileSync } from 'node:fs'
import { registerHooks } from 'node:module'
import { dirname, join, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

let hasRegisteredHooks = false
const cache = new Map()

function ensureTsHooks() {
  if (hasRegisteredHooks) return
  hasRegisteredHooks = true
  registerHooks({
    resolve(specifier, context, nextResolve) {
      try {
        return nextResolve(specifier, context)
      } catch (error) {
        if (!specifier.startsWith('.')) throw error
        return nextResolve(`${specifier}.ts`, context)
      }
    },
  })
}

export function resolveRepoRoot(explicitRoot, startDir = import.meta.dirname) {
  if (explicitRoot) return resolve(explicitRoot)
  if (process.env.SESSION_STRIP_REPO_ROOT) return resolve(process.env.SESSION_STRIP_REPO_ROOT)
  const pluginRoot = resolve(startDir, '..')
  const mcpConfigPath = join(pluginRoot, 'mcp_config.json')
  if (existsSync(mcpConfigPath)) {
    try {
      const mcp = JSON.parse(readFileSync(mcpConfigPath, 'utf8'))
      const args = mcp?.mcpServers?.strip?.args ?? []
      const repoArg = args.find(arg => typeof arg === 'string' && arg.startsWith('--repo-root='))
      if (repoArg) return resolve(repoArg.slice('--repo-root='.length))
    } catch {}
  }
  let dir = resolve(startDir)
  for (let depth = 0; depth < 6; depth += 1) {
    if (existsSync(join(dir, 'packages', 'session-strip', 'hooks', 'strip.ts'))) return dir
    const parent = dirname(dir)
    if (parent === dir) break
    dir = parent
  }
  return resolve(pluginRoot, '..', '..')
}

export const CORE_MODULES = ['strip', 'journal', 'steps', 'moves', 'drill', 'ribbon', 'view', 'calls', 'redact', 'plain', 'text']

export async function loadSessionStripCore(explicitRoot) {
  const repoRoot = resolveRepoRoot(explicitRoot)
  if (cache.has(repoRoot)) return cache.get(repoRoot)
  const builtCore = resolve(import.meta.dirname, '..', 'core.mjs')
  const promise = (existsSync(builtCore) ? import(pathToFileURL(builtCore).href) : loadSource(repoRoot)).then(modules => ({ repoRoot, ...modules }))
  cache.set(repoRoot, promise)
  return promise
}

async function loadSource(repoRoot) {
  ensureTsHooks()
  const load = async name => [name, await import(pathToFileURL(resolve(repoRoot, 'packages', 'session-strip', 'hooks', `${name}.ts`)).href)]
  return Object.fromEntries(await Promise.all(CORE_MODULES.map(load)))
}
