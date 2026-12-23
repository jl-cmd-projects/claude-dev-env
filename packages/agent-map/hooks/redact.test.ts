import { expect, test } from 'claude-code/testing'

import { redact } from './redact'
import { closingSentences, sentences } from './text'

const joined = (...parts: string[]): string => parts.join('')
const MIXED = 'a1B2c3D4e5'
const CANARY = 'hunter2'

const SECRETS: Record<string, string> = {
  'an environment line': `export DB_PASSWORD=${CANARY}`,
  'a quoted value with spaces': `API_SECRET="${CANARY} and more ${CANARY}"`,
  'a JSON field': `{"apiKey": "${CANARY}", "port": 80}`,
  'an escaped JSON field': `{\\"access_token\\": \\"${CANARY}\\"}`,
  'a YAML field': `password: ${CANARY} with spaces ${CANARY}`,
  'a header flag': `curl -H 'X-Api-Key: ${CANARY}'`,
  'an address query': `https://a.test/?token=${CANARY}&page=1`,
  'an authorization header': `Authorization: Basic ${CANARY}`,
  'a short pass name': `DB_PASS=${CANARY}`,
}

const TOKENS: Record<string, string> = {
  model: joined('sk-', 'ant-', MIXED.repeat(3)),
  host: joined('gh', 'o_', MIXED.repeat(4)),
  chat: joined('xo', 'xb-', MIXED.repeat(2)),
  cloud: joined('AK', 'IA', 'ABCDEFGH12345678'),
  web: joined('ey', 'J', MIXED, '.', MIXED, '.', MIXED),
}

for (const [name, text] of Object.entries(SECRETS))
  test(`masks ${name}`, () => {
    expect(redact(text)).not.toContain(CANARY)
  })

for (const [name, token] of Object.entries(TOKENS))
  test(`masks a bare ${name} token`, () => {
    expect(redact(`got ${token} back`)).toBe('got [hidden] back')
  })

test('everyday text and paths pass through untouched', () => {
  for (const text of ['npm run test -- login.test.ts', '/home/person/projects/sample-project/preview_tools/offline_sample_preview.py', 'shouldReconcileWhenUserAgentIsPresent()', '2 tests failed: login, logout'])
    expect(redact(text)).toBe(text)
})

test('a token cut by a length limit is masked or left out', () => {
  const token = TOKENS['host']!
  const said = `${'x '.repeat(3990)}${token} tail of the sentence.`
  expect(sentences(said).join(' ')).not.toContain(token.slice(0, 12))
  expect(closingSentences(`${'word '.repeat(2000)}\nerror: ${token}`)).toEqual(['error: [hidden]'])
})
