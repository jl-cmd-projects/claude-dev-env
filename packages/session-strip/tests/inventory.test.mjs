import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'

const plugin = path.join(path.dirname(fileURLToPath(import.meta.url)), '..')
const source = file => fs.readFileSync(path.join(plugin, file), 'utf8')
const filesIn = (folder, pattern) => fs.readdirSync(path.join(plugin, folder)).filter(file => pattern.test(file)).map(file => `${folder}/${file}`)

const rows = JSON.parse(source('tests/inventory.json'))
const listed = new Set(rows.flatMap(row => row.sources))
const named = rows.flatMap(row => row.tests.map(name => `${row.file}: ${name}`))
const COMMENT_OR_STRING = /('(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|`(?:\\.|[^`\\])*`)|\/\/.*|\/\*[\s\S]*?\*\//g
const uncommented = file => source(file).replace(COMMENT_OR_STRING, (_, string) => string ?? '')
const titlesIn = file => [...uncommented(file).matchAll(/\btest\(\s*(['"`])((?:(?!\1).)+)\1/g)].map(([, , title]) => `${file}: ${title}`)
const code = filesIn('hooks', /(?<!\.test)\.tsx?$/).map(source).join('\n')

test('every named test exists', () => {
  const written = new Set([...new Set(rows.map(row => row.file))].flatMap(titlesIn))
  assert.deepEqual(named.filter(each => !written.has(each)), [])
})

test('every behaviour has a live test, or says why it cannot', () => {
  const bare = rows.filter(row => row.tests.length === 0 || (!row.file.startsWith('e2e/') && !row.kitOnlyBecause))
  assert.deepEqual(bare.map(row => row.behaviour), [])
})

test('every live test belongs to exactly one behaviour', () => {
  const live = filesIn('e2e', /\.e2e\.mjs$/).flatMap(titlesIn)
  assert.deepEqual(live.filter(each => named.filter(other => other === each).length !== 1), [])
  assert.equal(live.length, filesIn('e2e', /\.e2e\.mjs$/).flatMap(file => uncommented(file).match(/(?<![.\w])test\(/g) ?? []).length)
})

test('every hook has a row', () => {
  const hooks = [...code.matchAll(/\bon\(\s*(['"`])([\w.]+)\1(?:\s*,\s*\{\s*component:\s*(['"`])(\w+)\3)?/g)].map(([, , event, , component]) => `hook:${event}${component ? `:${component}` : ''}`)
  assert.ok(hooks.length > 0)
  assert.equal(hooks.length, [...code.matchAll(/\bon\(/g)].length)
  assert.deepEqual(hooks.filter(each => !listed.has(each)), [])
})

test('every button has a key, and every key has a row', () => {
  const keys = [...code.matchAll(/<Button\b[^\n]*?\bkey=(?:"|\{[`'"])([\w-]+)/g)].map(([, key]) => `key:${key}`)
  assert.equal(keys.length, [...code.matchAll(/<Button\b/g)].length)
  assert.deepEqual(keys.filter(each => !listed.has(each)), [])
})
