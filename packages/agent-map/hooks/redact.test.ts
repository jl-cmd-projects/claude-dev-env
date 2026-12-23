import { expect, test } from 'claude-code/testing'

import { boundedTail, redact } from './redact'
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
  'a flag': `deploy --auth-token ${CANARY}`,
  'a header flag': `curl -H 'X-Api-Key: ${CANARY}'`,
  'a basic login': `curl -u admin:${CANARY} https://a.test`,
  'an address login': `postgres://admin:${CANARY}@db.test/main`,
  'an address query': `https://a.test/?token=${CANARY}&page=1`,
  'an authorization header': `Authorization: Basic ${CANARY}`,
  'a sentence': `The password is ${CANARY}`,
  'a private key': `-----BEGIN RSA PRIVATE KEY-----\n${CANARY}\n-----END RSA PRIVATE KEY-----`,
  'a short pass name': `DB_PASS=${CANARY}`,
  'an attached login': `curl -uadmin:${CANARY} https://a.test`,
  'a database password flag': `mysql -h db -p${CANARY} main`,
  'a password handed to another program': `sshpass -p ${CANARY} ssh a@host`,
  'an address password with an at sign': `postgres://admin:x@${CANARY}@db.test/main`,
  'an address password with a slash': `postgres://admin:x/${CANARY}@db.test/main`,
  'a key with no beginning': `${CANARY}\n-----END PRIVATE KEY-----`,
  'a bold field': `**password**: ${CANARY}`,
  'a bold field with the colon inside': `**password:** ${CANARY}`,
  'a cut private key': `-----BEGIN PRIVATE KEY-----\n${CANARY}`,
  'a value on the line after a colon': `Password:\n${CANARY}`,
  'a value on the line after an equals sign': `DB_PASSWORD=\r\n${CANARY}`,
  'a JSON value on the next line': `"password":\n  "${CANARY}"`,
  'a value on the line after two empty names': `TOKEN=\nPASSWORD:\n  ${CANARY}`,
  'a YAML block value': `password: |\n  ${CANARY}`,
}

const TOKENS: Record<string, string> = {
  model: joined('sk-', 'ant-', MIXED.repeat(3)),
  host: joined('gh', 'o_', MIXED.repeat(4)),
  chat: joined('xo', 'xb-', MIXED.repeat(2)),
  cloud: joined('AK', 'IA', 'ABCDEFGH12345678'),
  web: joined('ey', 'J', MIXED, '.', MIXED, '.', MIXED),
  hexadecimal: '0123456789abcdef'.repeat(3),
  unnamed: MIXED.repeat(5),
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

test('a long run of secret words is scanned quickly', () => {
  const started = Date.now()
  redact('token'.repeat(1600))
  redact(`token:${' '.repeat(190)}\n${' '.repeat(190)}`.repeat(20))
  expect(Date.now() - started).toBeLessThan(1000)
})

test('huge input is bounded before any pattern reads it', () => {
  const started = Date.now()
  sentences('<a>'.repeat(400_000))
  closingSentences('<a>\n'.repeat(400_000))
  expect(Date.now() - started).toBeLessThan(2000)
  expect(boundedTail(`${'x'.repeat(9000)}\nlast line`)).toBe('last line')
  expect(boundedTail('x'.repeat(9000))).toBe('')
})

test('a bare line of key material is masked', () => {
  const line = 'MIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSj'.repeat(2)
  expect(redact(`log\n${line}\nlog`)).toBe('log\n[hidden]\nlog')
})

test('decoration does not hide a secret from the sentences that are kept', () => {
  const said = `The **password** is ${CANARY} for now.`
  expect(sentences(said).join(' ')).not.toContain(CANARY)
  expect(closingSentences(said).join(' ')).not.toContain(CANARY)
})

test('masks a value padded into a column', () => {
  expect(redact(`password${' '.repeat(40)}=${' '.repeat(40)}hunter2`)).not.toContain('hunter2')
})

test('masks a quoted value on the line after an empty name', () => {
  expect(redact('TOKEN=\n            password="hunter2"')).not.toContain('hunter2')
})
