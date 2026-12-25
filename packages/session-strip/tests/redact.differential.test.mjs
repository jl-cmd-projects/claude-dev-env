import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { redact } from '../hooks/redact.ts'
import { SEED, sentences, shownParts } from './sentences.mjs'

test('no value shows in a sentence that hid it before the full-width rules', () => {
  const shownBefore = readFileSync(new URL('./shown-before.txt', import.meta.url), 'utf8').replaceAll('\n', '')
  const said = sentences(SEED, shownBefore.length)
  assert.deepEqual(said.filter((sentence, at) => shownParts(redact(sentence)) > Number(shownBefore[at])).slice(0, 5), [])
})
