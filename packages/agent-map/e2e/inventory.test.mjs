import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const packages = path.join(here, '..', '..')
const rows = JSON.parse(fs.readFileSync(path.join(here, 'inventory.json'), 'utf8'))
const source = file => fs.readFileSync(path.join(packages, file), 'utf8')
const listed = new Set(rows.flatMap(row => row.sources))

const hooksIn = text => [...text.matchAll(/\bon\('([\w.]+)'(?:, \{ component: '(\w+)')?/g)].map(([, event, component]) => `hook:${event}${component ? `:${component}` : ''}`)
const keysIn = text => [...text.matchAll(/(?:key=\{?[`'"]|`)(all-steps|[a-z]+)(?=:|['"`])/g)].map(([, key]) => `key:${key}`)

test('every named test exists', () => {
  const missing = rows.flatMap(row => row.tests).filter(each => !source(each.file).includes(each.name))
  assert.deepEqual(missing, [])
})

test('every feature has a live test, or says why it cannot', () => {
  const bare = rows.filter(row => !row.tests.some(each => each.file.includes('/e2e/')) && !row.kitOnlyBecause)
  assert.deepEqual(bare.map(row => row.feature), [])
})

test('every hook of the map has a row', () => {
  assert.deepEqual(hooksIn(source('agent-map/hooks/register.tsx')).filter(each => !listed.has(each)), [])
})

test('every button of the map has a row', () => {
  const keys = keysIn(source('agent-map/hooks/draw.tsx'))
  assert.ok(keys.length > 8)
  assert.deepEqual(keys.filter(each => !listed.has(each)), [])
})
