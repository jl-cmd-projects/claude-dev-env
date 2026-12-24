import { expect, test } from 'claude-code/testing'

import { closingRead, redact } from './redact.ts'

const joined = (...parts: string[]): string => parts.join('')
const MIXED = 'a1B2c3D4e5'
const CANARY = 'hunter2'
const VALUE = 'Zq7Xw9Kp4Lm2'

function seeded(seed: number): (limit: number) => number {
  let state = seed >>> 0
  return limit => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0
    return Math.floor((state / 4294967296) * limit)
  }
}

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
  'a password named with no verb': `Is the password fake-${CANARY} still right?`,
  'a secret named with no verb': `use secret ${CANARY} here`,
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
}

const MORE_SECRETS: Record<string, string> = {
  'a token parameter in a header': `Authorization: Token token="${CANARY}"`,
  'a digest header': `Authorization: Digest username="bob", response="${CANARY}"`,
  'a header quoted as a whole with inner quotes': `curl -H "Authorization: Token token=\\"${CANARY}\\"" https://a.test`,
  'a header after another quoted word': `run 'a' Authorization: Token token='${CANARY}'`,
  'a value holding a comma': `password: abc,${CANARY}`,
  'a value holding a brace': `password: abc}${CANARY}`,
  'a value holding a semicolon': `password=abc;${CANARY}`,
  'a value holding an ampersand': `TOKEN=abc&${CANARY}`,
  'a bold name with equals': `**password**=${CANARY}`,
  'a doubled equals': `password == ${CANARY}`,
  'a quoted login with a space': `curl -u "admin:my ${CANARY}" https://a.test`,
  'a quoted long login with a space': `curl --user 'admin:my ${CANARY}' https://a.test`,
  'an attached quoted login': `curl -u"admin:my ${CANARY}" https://a.test`,
  'an attached login quoted in part': `curl -uadmin:"my ${CANARY}" https://a.test`,
  'an attached quoted login with a spaced name': `curl -u"my admin:${CANARY}" https://a.test`,
  'a header whose value repeats its quote': `curl -H 'Authorization: Token token='${CANARY}'' https://a.test`,
  'a login whose quote is not closed': `curl -u "admin:my ${CANARY}`,
  'a login whose quote is left open over lines': `curl -u "admin:x\n${CANARY}`,
  'a flag value quoted in part': `deploy --password pre"my ${CANARY}"`,
  'a passcode': `passcode=${CANARY}`,
  'a pin': `USER_PIN=${CANARY}`,
  'a pswd': `pswd: ${CANARY}`,
  'an otp flag': `deploy --otp ${CANARY}`,
  'a pin in words': `the pin is ${CANARY}`,
  'a quoted query value': `https://a.test/?token="${CANARY}"`,
  'a single quoted query value before another key': `https://a.test/?token='${CANARY}'&page=1`,
  'a query value holding a hash': `https://a.test/?password=ab#${CANARY}`,
  'an attached login with a quoted user': `curl -u"admin":${CANARY} host`,
  'an attached login quoted on both sides': `curl -u'admin':'${CANARY}' host`,
  'a login with an escaped quote': `curl -u "admin:a\\"b ${CANARY}" host`,
  'a login with an escaped space': `curl -u admin:a\\ ${CANARY} host`,
  'a long login with an escaped quote': `curl --user "admin:a\\" ${CANARY}" host`,
  'a long login with escaped spaces': `curl --user=admin:a\\ b\\ ${CANARY} host`,
  'a database password with an escaped space': `mysql -pa\\ ${CANARY} main`,
  'a database password with an escaped quote': `mysql -p"a\\"b ${CANARY}" main`,
  'a quoted name with a comma in its value': `"password": abc,${CANARY}`,
  'a quoted name with a brace in its value': `'password': abc}${CANARY}`,
  'a JSON string that no field follows': `"password": "abc",${CANARY}`,
  'a camel case pin': `userPin=${CANARY}`,
  'a camel case one time password': `loginOtp: ${CANARY}`,
  'a camel case pin in words': `the userPin is ${CANARY}`,
  'a camel case flag': `run --loginOtp ${CANARY}`,
  'an authorization value on the next line': `Authorization:\nBasic ${CANARY}`,
  'an indented authorization value on the next line': `headers:\n  Authorization:\n    Basic ${CANARY}`,
  'a quoted authorization key with its value on the next line': `{\n  "authorization":\n    "Basic ${CANARY}"\n}`,
  'a value on the line after a doubled equals': `password ==\n${CANARY}`,
}

test('a value ends with its quotes, its word or its query key, and a spaced value with its line', () => {
  expect(redact('https://a.test/?token=abc&page=1')).toBe('https://a.test/?token=[hidden]&page=1')
  expect(redact('{"apiKey": "abc", "port": 80}')).toBe('{"apiKey": [hidden], "port": 80}')
  expect(redact('{"Authorization": "Bearer abcdefgh123", "port": 80}')).toBe('{"Authorization": [hidden], "port": 80}')
  expect(redact('password: abc, host: db')).toBe('password: [hidden]')
  expect(redact("curl -H 'Authorization: Basic abc' https://a.test")).toBe("curl -H 'Authorization: [hidden]' https://a.test")
  expect(redact('curl -u admin:abc https://a.test')).toBe('curl -u [hidden] https://a.test')
  expect(redact('run with API_KEY=abc then open the page')).toBe('run with API_KEY=[hidden] then open the page')
  expect(redact('Authorization: Basic abc def\nport: 80')).toBe('Authorization: [hidden]\nport: 80')
})

test('words that only contain a short name are left alone', () => {
  for (const said of ['spin=3 and opinion: fine', 'spinner: on', 'pinned: yes', 'the option is set', 'hotpot: lunch']) expect(redact(said)).toBe(said)
})

for (const [name, text] of Object.entries(MORE_SECRETS))
  test(`masks ${name}`, () => {
    expect(redact(text)).not.toContain(CANARY)
  })

const SPACED_KEY_NAMES: Record<string, string> = {
  'a spaced key name': `API key: ${CANARY}`,
  'a spaced key name with equals': `set the API key = ${MIXED.repeat(2)}${CANARY}`,
  'a capital access key': `Access key: ${CANARY}`,
  'a spaced private key': `private key: ${CANARY}`,
  'a spaced secret key': `secret key: ${CANARY}`,
  'a value after ordinary words': `The password is saved as ${CANARY}`,
  'a value after a named place': `password for admin is ${CANARY}`,
  'a value set to a word': `password set to ${CANARY}`,
  'a cookie with two parts': `Cookie: theme=dark; session=${CANARY}`,
  'a lone login handed to curl': `sudo curl -u ${CANARY} https://a.test`,
  'a quote left open after ordinary words': `token: the "open\n${CANARY}`,
  'plain words after a passphrase': `passphrase: correct horse ${CANARY}`,
}

for (const [name, text] of Object.entries(SPACED_KEY_NAMES))
  test(`masks ${name}`, () => {
    expect(redact(text)).not.toContain(CANARY)
  })

test('a plain word or phrase said as the value is hidden', () => {
  expect(redact('The password is swordfish')).toBe('The password is [hidden]')
  expect(redact('The passphrase is correct horse battery staple and the page works')).toBe('The passphrase is [hidden] and the page works')
  expect(redact('Change the password to swordfish on the server')).toBe('Change the password to [hidden] on the server')
})

const READABLE = [
  'Reset token is broken on mobile, fix it',
  'Rename token to session id in the API docs',
  'Move the pin to the left corner',
  'Fix password "show" button on the login page',
  'Fix the token: count shown in the footer',
  'Fix secret.ts: import path is wrong',
  'Design tokens: update colours and spacing',
  'Fix authorization: admins cannot open the page',
  'Bearer authentication needs tests',
  'Tests pass: 12 of 12',
  'Tests pass: 1316 of 1316',
  'max_tokens=4096 breaks long replies, raise it',
  'python train.py --max-tokens 4096 --epochs 3',
  'git push -u origin main, then open the pull request',
  'sudo -u postgres psql',
  'pip install --user requests and run tests',
  'npm run build -- --token-limit 500 and compare',
  'Document the --token flag in the README',
  'The password is weak. Should I change it?',
  'The password is saved, but the deploy is still open.',
  'The token is still waiting for your approval.',
  'Secrets: two are left to rotate.',
  'I fixed the password "show" button.',
  'Secrets:\n- hidden on the row\n\nEverything is merged and nothing is left.',
]

test('step names, questions and closing messages that only mention a secret keep every word', () => {
  for (const said of READABLE) expect(redact(said)).toBe(said)
})

const PLACES: ((value: string) => string)[] = [
  value => `API key: ${value}`,
  value => `set API_KEY=${value} and run the tests`,
  value => `The password is ${value}, then ship it`,
  value => `password: ${value} is the old one`,
  value => `deploy --auth-token ${value} --quiet`,
  value => `curl -u admin:${value} https://a.test`,
  value => `I ran "log in with password=${value}" and it works`,
  value => `{"token": "${value}", "port": 80}`,
  value => `Authorization: Bearer ${value}`,
  value => `password:\n  ${value}\n`,
  value => `The secret is\n${value}`,
]

for (const seed of [11, 404, 9090])
  test(`seed ${seed}: a secret among ordinary sentences stays hidden and hiding twice changes nothing`, () => {
    const below = seeded(seed)
    for (let run = 0; run < 400; run += 1) {
      const parts = Array.from({ length: 1 + below(4) }, () => (below(2) === 0 ? READABLE[below(READABLE.length)]! : PLACES[below(PLACES.length)]!(VALUE)))
      const said = parts.join(['\n', '. ', ' '][below(3)])
      const shown = redact(said)
      expect({ said, isLeaked: shown.includes(VALUE), again: redact(shown) }).toEqual({ said, isLeaked: false, again: shown })
    }
  })

test('cutting a long message never keeps a value whose name was cut off', () => {
  for (const opening of [`password:\n  ${CANARY}`, `The password is\n${CANARY}`, `API_KEY="ab\n${CANARY}"`, `Authorization:\nBasic ${CANARY}`])
    for (let extra = 0; extra < 13; extra += 1)
      for (let lines = 612; lines < 617; lines += 1) {
        const said = `${opening}\n${'x'.repeat(extra)}\n${'line of work\n'.repeat(lines)}`
        const kept = closingRead(said).said
        expect({ opening, extra, lines, isLeaked: kept.includes(CANARY) }).toEqual({ opening, extra, lines, isLeaked: false })
      }
})

test('a closing message says when words were hidden with the value', () => {
  expect(closingRead(`I ran log in with password=${CANARY}\nAll merged.`).hidesWords).toBe(false)
  expect(closingRead('password: rotated, but the deploy is still open\nAll merged.').hidesWords).toBe(true)
  expect(closingRead('password="abc\nThe deploy is still open.').hidesWords).toBe(true)
})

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
  for (const text of ['npm run test -- login.test.ts', '/home/person/projects/sample-project/preview_tools/offline_studio_preview.py', 'shouldReconcileWhenUserAgentIsPresent()', '2 tests failed: login, logout'])
    expect(redact(text)).toBe(text)
})

test('a long run of secret words is scanned quickly', () => {
  const started = Date.now()
  redact('token'.repeat(1600))
  expect(Date.now() - started).toBeLessThan(1000)
})

test('huge input is bounded before any pattern reads it', () => {
  expect(closingRead(`${'x '.repeat(9000)}\nlast line`).said).toBe('last line')
  expect(closingRead('x '.repeat(9000)).said).toBe('')
})

test('a bare line of key material is masked', () => {
  const line = 'MIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSj'.repeat(2)
  expect(redact(`log\n${line}\nlog`)).toBe('log\n[hidden]\nlog')
})

test('masks a value padded into a column', () => {
  expect(redact(`password${' '.repeat(40)}=${' '.repeat(40)}hunter2`)).not.toContain('hunter2')
})

test('masks a quoted value on the line after an empty name', () => {
  expect(redact('TOKEN=\n            password="hunter2"')).not.toContain('hunter2')
})

const ESC = '\u001b'
const STACKED = `${ESC}[1m${ESC}[38;5;196m`
const NESTED = `${ESC}[${ESC}[31m32m`
const INTERRUPTIONS = ['\u0000', '\u0007', '\u0008', ESC, '\u007f', '\u0085', '\u009b31m', `${ESC}[31m`, STACKED, NESTED, `${ESC}[0m\u0000${ESC}[K`, `${ESC}]8;;https://a.test\u0007`, `${ESC}]0;title${ESC}\\`]
const AROUND: [string, string][] = [
  ['export API_TOKEN=', ''],
  ['password: ', ''],
  ['The password is ', ' today'],
  ['deploy --auth-token ', ''],
  ['https://admin:', '@a.test/path'],
  ['Authorization: Bearer ', ''],
]
const HALVES = ['Zq7Xw9', 'Kp4Lm2']

test('a control code inside or just before a secret does not uncover part of it', () => {
  for (const [before, after] of AROUND)
    for (const code of INTERRUPTIONS)
      for (const said of [`${before}${HALVES[0]}${code}${HALVES[1]}${after}`, `${before}${code}${VALUE}${after}`, `${before.slice(0, 4)}${code}${before.slice(4)}${VALUE}${after}`]) {
        const shown = redact(said)
        expect({ said: JSON.stringify(said), leaked: HALVES.filter(half => shown.includes(half)) }).toEqual({ said: JSON.stringify(said), leaked: [] })
      }
})

for (const seed of [3, 17, 2024, 77777])
  test(`seed ${seed}: control codes between any two characters never uncover a secret`, () => {
    const below = seeded(seed)
    for (let run = 0; run < 300; run += 1) {
      const [before, after] = AROUND[below(AROUND.length)]!
      const held = [...`${before}${VALUE}${after}`, '']
      for (let cut = 0, cuts = 1 + below(5); cut < cuts; cut += 1) {
        const at = below(held.length)
        held[at] = `${INTERRUPTIONS[below(INTERRUPTIONS.length)]}${held[at]}`
      }
      const said = held.join('')
      const shown = redact(said)
      expect({ seed, run, said: JSON.stringify(said), isLeaked: /Zq7X|w9Kp|4Lm2/.test(shown) }).toEqual({ seed, run, said: JSON.stringify(said), isLeaked: false })
    }
  })

test('line breaks stay, so one line of masking does not reach the next', () => {
  expect(redact('password: abc\r\nnext\vline\fmore\ttab\nend')).toContain('\nnext\vline\fmore\ttab\nend')
})

const JOINED_BY_NUL = [
  `node\u0000server.js\u0000--token\u0000${VALUE}`,
  `deploy\u0000--password\u0000${VALUE}\u0000--quiet`,
  `HOME=/root\u0000API_TOKEN=${VALUE}\u0000SHELL=/bin/sh`,
  `login\u0000-u\u0000admin:${VALUE}\u0000a.test`,
  `mysql\u0000-h\u0000db\u0000-p${VALUE}`,
  `x\u0000Authorization: Bearer ${VALUE}`,
  `TOKEN=Zq7Xw9\u0000Kp4Lm2`,
]

test('a secret among NUL separated words is hidden whether the NUL divides words or a value', () => {
  for (const said of JOINED_BY_NUL) {
    const shown = redact(said)
    expect({ said: JSON.stringify(said), leaked: HALVES.filter(half => shown.includes(half)) }).toEqual({ said: JSON.stringify(said), leaked: [] })
  }
})

test('a carriage return between a secret name and its value hides nothing from the mask', () => {
  for (const name of ['password:', 'TOKEN=', 'The password is', 'deploy --auth-token', 'Authorization: Bearer'])
    for (const gap of ['\r', ' \r', '\r ', '\r\r', ' \r\u0000', '\u001b[0m\r']) {
      const said = `${name}${gap}${VALUE}`
      expect({ said: JSON.stringify(said), isLeaked: redact(said).includes(VALUE) }).toEqual({ said: JSON.stringify(said), isLeaked: false })
    }
})

const HOSTILE = ['\u001b]', '\u009d', '\u001b[', '\u009b0', '\u001b\u001b[31m[', '\u001b[\u001b[31m32m', '\u0000', '\r', '\u0000--token\u0000', 'password:\r', 'TOKEN=a\u0000', '\u001b]8;;', 'a\u0000b ']

test('runs of openers, nested codes and control characters are masked quickly', () => {
  for (const unit of [...HOSTILE, `${'\u001b['.repeat(2000)}${'m'.repeat(2000)}`]) {
    const started = Date.now()
    redact(unit.repeat(Math.ceil(9000 / unit.length)))
    expect({ unit: JSON.stringify(unit.slice(0, 20)), isQuick: Date.now() - started < 1000 }).toEqual({ unit: JSON.stringify(unit.slice(0, 20)), isQuick: true })
  }
})

for (const seed of [5, 41, 909, 123456])
  test(`seed ${seed}: separators and returns around the words of a command never uncover its secret`, () => {
    const below = seeded(seed)
    const gaps = ['\u0000', '\r', ' ', ' \u0000', '\u0000\r', '\u001b[0m ']
    const words = [['deploy', '--token', VALUE], ['x', 'API_TOKEN=', VALUE], ['login', 'password:', VALUE], ['run', 'sshpass', '-p', VALUE], ['the', 'password', 'is', VALUE]]
    for (let run = 0; run < 300; run += 1) {
      const held = words[below(words.length)]!
      const separator = run % 2 === 0 ? '\u0000' : ''
      const said = held.map((word, at) => (at === 0 ? word : `${separator || gaps[below(gaps.length)]}${word}`)).join('')
      expect({ seed, run, said: JSON.stringify(said), isLeaked: redact(said).includes(VALUE) }).toEqual({ seed, run, said: JSON.stringify(said), isLeaked: false })
    }
  })

function expectHidden(said: string): void {
  expect({ said, isLeaked: redact(said).includes(CANARY) }).toEqual({ said, isLeaked: false })
}

const NAMES = ['credentials:', 'credentials=', 'secrets:', 'secrets =', '"password":', '**password:**', '- api_key:', 'issue #4 password:', 'deploy --auth-token']
const OPEN_VALUES = ['', '  ', ' |', ' >-', ' |2-', ' >+1', ' | # note', ' !!str |', ' &main >-', ' # note', ' # set token: later', ' \\', ' [', ' {', ' (', ' "', " '", ' \\"', ' "other', " 'other", ' "other\\"', ' \"\"\"']
const NEXT_LINES = [
  CANARY,
  `"${CANARY}"`,
  `  - password: "${CANARY}"`,
  `  deploy --auth-token "${CANARY}"`,
  `  ${CANARY} --token other`,
  `\n\n  ${CANARY}`,
  `# note\n${CANARY}`,
  `- other\n  more\n- ${CANARY}`,
  `  password:\n    other\n  db: ${CANARY}`,
  `other\nport: 80\n${CANARY}`,
]

for (const name of NAMES)
  test(`hides all that follows ${name} when its value is left open`, () => {
    for (const open of OPEN_VALUES) for (const next of NEXT_LINES) expectHidden(`${name}${open}\n${next}`)
  })

test('hides all that follows a quote that is not closed or not the whole value', () => {
  for (const name of [...NAMES, 'The password is', 'The password is:', 'use the token'])
    for (const value of [`"${CANARY}`, `"other ${CANARY}`, `'other ${CANARY}`, `\\"other ${CANARY}`, `"other\\" ${CANARY}"`, `"other"${CANARY}`, `ot"her ${CANARY}`.replace('ot"her', '"ot"her')]) expectHidden(`${name} ${value}`)
})

test('hides the lines after a sentence that ends on its secret', () => {
  for (const said of [`The password is\nother ${CANARY}`, `The password is:\n\nother ${CANARY}`, `The password is: ${CANARY}`]) expectHidden(said)
})

test('what stands before an open value stays, and a closed value leaves what follows', () => {
  expect(redact(`port: 80\npassword: |\n  other\nhost: a`)).toBe('port: 80\npassword: [hidden]')
  expect(redact(`private_key:\n-----BEGIN PRIVATE KEY-----\n${CANARY}\n-----END PRIVATE KEY-----\nport: 80`)).toBe('private_key:\n[hidden]')
  expect(redact(`password: ${CANARY}\nport: 80`)).toBe('password: [hidden]\nport: 80')
  expect(redact(`{"apiKey": "${CANARY}", "port": 80}`)).toBe('{"apiKey": [hidden], "port": 80}')
  expect(redact('Enter the password:')).toBe('Enter the password:')
  expect(redact('steps:\n  - run the tests')).toBe('steps:\n  - run the tests')
})

test('the end of a key after an open value still hides what came before it', () => {
  expect(redact(`${CANARY}\ntoken:\n-----END PRIVATE KEY-----`)).not.toContain(CANARY)
})

test('an open value split by control characters stays hidden', () => {
  for (const said of [`x --token\u0000"other\u0000${CANARY} more`, `x\u0000password:\u0000|\n${CANARY}`, `x --token\u0000\\\n${CANARY}`]) expectHidden(said)
})

test('a value that looks like a block header is still hidden', () => {
  for (const value of [`#${CANARY}`, `!${CANARY}`, `&${CANARY}`, `|${CANARY}`, `# ${CANARY}`, `| ${CANARY}`, `!a ${CANARY}`])
    for (const first of ['password:', 'password: ', 'TOKEN=', 'TOKEN = '])
      expect({ first, value, isLeaked: redact(`${first}${value}`).includes(CANARY) }).toEqual({ first, value, isLeaked: false })
})

test('empty names, padded gaps and unclosed quotes over many lines are masked quickly', () => {
  const pad = ' '.repeat(190)
  const units = [`token:${pad}\n${pad}"x`, `token${pad}:${pad}\n${pad}"x`, `token${pad}=${pad}\n${pad}'x`, `token:${pad}|\n`, `token${pad}`, 'token:\n"', 'token:\n', 'token: |', 'token: !a ', '!token: ', '&a ', 'token: # ', '- token:\n', 'token: x ', 'token: "a" ', 'token.', '--token ', 'token is ', 'token: x\n\n\n', '\u0000"a', 'token:\u0000"[hid\u0000den]\u0000][hi ', ' \n', '\u200d', '\u200b']
  for (const unit of units)
    for (const said of [unit.repeat(Math.ceil(8000 / unit.length)), `password:${unit.repeat(Math.ceil(7900 / unit.length))}\n"x`]) {
      const started = Date.now()
      redact(said)
      expect({ unit: JSON.stringify(unit), isQuick: Date.now() - started < 250 }).toEqual({ unit: JSON.stringify(unit), isQuick: true })
    }
})

const ZERO_WIDTH = ['\u200b', '\u200c', '\u200d', '\u2060', '\ufeff', '\u00ad', '\u061c', '\u180e', '\u200e', '\u202e', '\u2063', '\u2069', '\ufff9', '\u{e0061}', '\u200d\u00ad\u200d', '\u200b\u200d', '\u0085\u200d\u0085']

test('a zero-width character anywhere in a secret or its name does not uncover it', () => {
  for (const [before, after] of AROUND)
    for (const hidden of ZERO_WIDTH) {
      const plain = `${before}${VALUE}${after}`
      for (let at = 0; at <= plain.length; at += 1) {
        const said = `${plain.slice(0, at)}${hidden}${plain.slice(at)}`
        const shown = redact(said).replace(/[\u0085\p{Cf}]/gu, '')
        expect({ said: JSON.stringify(said), isLeaked: /Zq7X|w9Kp|4Lm2/.test(shown) }).toEqual({ said: JSON.stringify(said), isLeaked: false })
      }
    }
})

test('a zero-width character inside a bare token does not uncover it', () => {
  for (const token of Object.values(TOKENS))
    for (const hidden of ZERO_WIDTH)
      expect(redact(`got ${token.slice(0, 9)}${hidden}${token.slice(9)} back`)).toBe('got [hidden] back')
})

test('a joined emoji keeps its joiner', () => {
  expect(redact('done \u{1f469}\u200d\u{1f4bb} now')).toBe('done \u{1f469}\u200d\u{1f4bb} now')
})
