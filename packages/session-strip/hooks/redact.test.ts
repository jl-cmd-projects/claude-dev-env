import { expect, test } from 'claude-code/testing'

import { closingPart, closingRead, redact, redactHead, redactUpTo } from './redact.ts'
import { EMPTY, clean, questionIn, view } from './strip.ts'
import { clip } from './text.ts'

const joined = (...parts: string[]): string => parts.join('')
const MIXED = 'a1B2c3D4e5'
const CANARY = 'hunter2'
const DASHES = '-'.repeat(5)

const SECRETS: Record<string, string> = {
  'an environment line': `export DB_PASSWORD=${CANARY}`,
  'a quoted value with spaces': `API_SECRET="${CANARY} and more ${CANARY}"`,
  'a JSON field': `{"apiKey": "${CANARY}", "port": 80}`,
  'an escaped JSON field': `{\\"access_token\\": \\"${CANARY}\\"}`,
  'a YAML field': `password: ${CANARY} with spaces ${CANARY}`,
  'a flag': `deploy --auth-token ${CANARY}`,
  'a header flag': `fetch -H 'X-Api-Key: ${CANARY}'`,
  'a basic login': `fetch -u admin:${CANARY} https://a.test`,
  'an address login': `postgres://admin:${CANARY}@db.test/main`,
  'an address query': `https://a.test/?token=${CANARY}&page=1`,
  'an authorization header': `Authorization: Basic ${CANARY}`,
  'a sentence': `The password is ${CANARY}`,
  'a password named with no verb': `Is the password fake-${CANARY} still right?`,
  'a secret named with no verb': `use secret ${CANARY} here`,
  'a private key': `${DASHES}BEGIN RSA PRIVATE KEY-----\n${CANARY}\n-----END RSA PRIVATE KEY-----`,
  'a short pass name': `DB_PASS=${CANARY}`,
  'an attached login': `fetch -uadmin:${CANARY} https://a.test`,
  'a database password flag': `mysql -h db -p${CANARY} main`,
  'a password handed to another program': `sshpass -p ${CANARY} ssh a@host`,
  'an address password with an at sign': `postgres://admin:x@${CANARY}@db.test/main`,
  'an address password with a slash': `postgres://admin:x/${CANARY}@db.test/main`,
  'a key with no beginning': `${CANARY}\n-----END PRIVATE KEY-----`,
  'a bold field': `**password**: ${CANARY}`,
  'a bold field with the colon inside': `**password:** ${CANARY}`,
  'a value padded into a column': `password${' '.repeat(40)}=${' '.repeat(40)}${CANARY}`,
  'a quoted value on the line after an empty name': `TOKEN=\n            password="${CANARY}"`,
  'a cut private key': `${DASHES}BEGIN PRIVATE KEY-----\n${CANARY}`,
  'a token parameter in a header': `Authorization: Token token="${CANARY}"`,
  'a digest header': `Authorization: Digest username="bob", response="${CANARY}"`,
  'a header quoted as a whole with inner quotes': `fetch -H "Authorization: Token token=\\"${CANARY}\\"" https://a.test`,
  'a header after another quoted word': `run 'a' Authorization: Token token='${CANARY}'`,
  'a value holding a comma': `password: abc,${CANARY}`,
  'a value holding a brace': `password: abc}${CANARY}`,
  'a value holding a semicolon': `password=abc;${CANARY}`,
  'a value holding an ampersand': `TOKEN=abc&${CANARY}`,
  'a bold name with equals': `**password**=${CANARY}`,
  'a doubled equals': `password == ${CANARY}`,
  'a quoted login with a space': `fetch -u "admin:my ${CANARY}" https://a.test`,
  'a quoted long login with a space': `fetch --user 'admin:my ${CANARY}' https://a.test`,
  'an attached quoted login': `fetch -u"admin:my ${CANARY}" https://a.test`,
  'an attached login quoted in part': `fetch -uadmin:"my ${CANARY}" https://a.test`,
  'an attached quoted login with a spaced name': `fetch -u"my admin:${CANARY}" https://a.test`,
  'a header whose value repeats its quote': `fetch -H 'Authorization: Token token='${CANARY}'' https://a.test`,
  'a login whose quote is not closed': `fetch -u "admin:my ${CANARY}`,
  'a login whose quote is left open over lines': `fetch -u "admin:x\n${CANARY}`,
  'a flag value quoted in part': `deploy --password pre"my ${CANARY}"`,
  'a passcode': `passcode=${CANARY}`,
  'a pin': `USER_PIN=${CANARY}`,
  'a pswd': `pswd: ${CANARY}`,
  'an otp flag': `deploy --otp ${CANARY}`,
  'a pin in words': `the pin is ${CANARY}`,
  'a quoted query value': `https://a.test/?token="${CANARY}"`,
  'a single quoted query value before another key': `https://a.test/?token='${CANARY}'&page=1`,
  'a query value holding a hash': `https://a.test/?password=ab#${CANARY}`,
  'an attached login with a quoted user': `fetch -u"admin":${CANARY} host`,
  'an attached login quoted on both sides': `fetch -u'admin':'${CANARY}' host`,
  'a login with an escaped quote': `fetch -u "admin:a\\"b ${CANARY}" host`,
  'a login with an escaped space': `fetch -u admin:a\\ ${CANARY} host`,
  'a long login with an escaped quote': `fetch --user "admin:a\\" ${CANARY}" host`,
  'a long login with escaped spaces': `fetch --user=admin:a\\ b\\ ${CANARY} host`,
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
  'an API key named with a space': `API key: ${CANARY}`,
  'a private key named with a space': `private key: ${CANARY}`,
  'an access key named with a space': `Access key = ${CANARY}`,
  'a secret key named with a space': `secret key:\n${CANARY}`,
  'a login after bundled flags': `fetch -su admin:${CANARY} https://a.test`,
  'a quoted login after bundled flags': `fetch -sSLu "admin:my ${CANARY}" https://a.test`,
  'a login attached to bundled flags': `fetch -suadmin:${CANARY} https://a.test`,
  'a container login': `docker login -u bob -p ${CANARY} host.test`,
  'an attached container login': `podman login host.test -p${CANARY}`,
  'a chart login': `helm registry login host.test -u bob -p '${CANARY}'`,
  'a cloud login': `az login --service-principal -u app -p ${CANARY} --tenant t`,
  'a cache login': `redis-cli -h db -a ${CANARY} ping`,
  'an auth line in a settings file': `//host.test/:_auth=${CANARY}`,
  'an auth environment line': `REDIS_AUTH=${CANARY}`,
  'an auth header': `X-Auth: ${CANARY}`,
  'a quoted auth field': `{"auth": "${CANARY}"}`,
  'an auth flag': `deploy --auth ${CANARY}`,
  'a camel case auth name': `redisAuth=${CANARY}`,
  'a password that is now something': `The password is now ${CANARY}`,
  'a password that was set to something': `The password was set to ${CANARY}`,
  'a password that is still something': `The password is still: ${CANARY}`,
  'a password that is now something on the next line': `The password is now\nother ${CANARY}`,
  'a password that is now something quoted': `The password is now "other ${CANARY}"`,
  'a passphrase of several words': `The passphrase is correct horse ${CANARY} staple`,
  'a new passphrase of several words': `The passphrase is now set to correct horse battery ${CANARY}`,
}

test('ordinary sentences near these names keep their words', () => {
  for (const said of ['auth: fix the login page', 'fix(auth): keep the session', 'Ask the author: is it done', 'docker run -p 80:80 app', 'Fix docker login on Windows', 'tar -xu notes', 'ps -eu root', 'redis-cli ping -a', 'Write the passphrase prompt'])
    expect(redact(said)).toBe(said)
  expect(redact('The passphrase is required for the deploy step')).toBe('The passphrase is [hidden] for the deploy step')
  expect(redact('The passphrase is correct horse battery staple for the vault')).toBe('The passphrase is [hidden] for the vault')
  expect(redact('The password is still valid for a week')).toBe('The password is still [hidden] for a week')
})

test('the words after a value stay when the value ends', () => {
  expect(redact('https://a.test/?token=abc&page=1')).toBe('https://a.test/?token=[hidden]&page=1')
  expect(redact('{"apiKey": "abc", "port": 80}')).toBe('{"apiKey": [hidden], "port": 80}')
  expect(redact('{"Authorization": "Bearer abcdefgh123", "port": 80}')).toBe('{"Authorization": [hidden], "port": 80}')
  expect(redact('password: abc, host: db')).toBe('password: [hidden], host: db')
  expect(redact("fetch -H 'Authorization: Basic abc' https://a.test")).toBe("fetch -H 'Authorization: [hidden]' https://a.test")
  expect(redact('fetch -u admin:abc https://a.test')).toBe('fetch -u [hidden] https://a.test')
  expect(redact('run with API_KEY=abc then open the page')).toBe('run with API_KEY=[hidden] then open the page')
  expect(redact('The token is refreshed on every login.')).toBe('The token is [hidden] on every login.')
})

test('hiding what is already hidden keeps the words around it', () => {
  for (const said of [`log in with password=${CANARY} then ship it`, `API key: ${CANARY}\nport: 80`, `run --token ${CANARY} then ship it`, `{"apiKey": "${CANARY}", "port": 80}`, `password:\n${CANARY}`, `use token ${CANARY} : then ship it`, `use token ${CANARY} = then ship it`, `token=>${CANARY} then ship it`, ...Object.values(SECRETS)])
    expect(redact(redact(said))).toBe(redact(said))
})

test('words that only contain a short name are left alone', () => {
  for (const said of ['spin=3 and opinion: fine', 'spinner: on', 'pinned: yes', 'the option is set', 'hotpot: lunch']) expect(redact(said)).toBe(said)
})

for (const [name, text] of Object.entries(SECRETS))
  test(`masks ${name}`, () => {
    expect(redact(text)).not.toContain(CANARY)
  })

const NAME_SIGN_VALUE = [
  `config["password"] = ${CANARY}`,
  `process.env['API_TOKEN'] = '${CANARY}'`,
  `os.environ["DB_PASSWORD"]=${CANARY}`,
  `settings['db']['password']['prod'] = ${CANARY}`,
  `config["password"]: ${CANARY}`,
  `config["password"] = "open\n${CANARY}`,
  `{"password" => "${CANARY}"}`,
  `https://a.test/?user[password]=${CANARY}&page=1`,
  `password (prod) = ${CANARY}`,
  `password(prod)=${CANARY}`,
  `password (prod): ${CANARY}`,
  `password[0]=${CANARY}`,
  `password [prod] = ${CANARY}`,
  `password [prod]: ${CANARY}`,
  `PASSWORD ?= ${CANARY}`,
  `ENV["API_KEY"] ||= "${CANARY}"`,
  `ENV["API_KEY"] ||= "open\n${CANARY}"`,
  `headers["Authorization"] = "Basic ${CANARY}"`,
  `api_key\\=${CANARY}`,
  `user%5Bpassword%5D=${CANARY}`,
  `password=\u201emy own ${CANARY}\u201c then`,
  ...['CRED', 'OPENAI_KEY', 'STRIPE_KEY', 'ENCRYPTION_KEY', 'openai_key', 'encryptionKey', 'JWT', 'jwt', 'bearer', 'pw', 'DB_PW', 'dbPw', 'passkey', 'CREDS', 'aws_creds', 'MFA_CODE', 'mfaCode', 'totp', 'AccountKey'].flatMap(name => [`${name}=${CANARY}`, `${name}: ${CANARY}`]),
  ...['password=', 'password: ', 'TOKEN = ', '**password:** ', 'The password is ', 'deploy --password '].flatMap(before => [
    `${before}\`my own ${CANARY}\` then`,
    `${before}\u201cmy own ${CANARY}\u201d then`,
    `${before}\u2018my own ${CANARY}\u2019 then`,
    `${before}\`my own, key: ${CANARY}\` then`,
    `${before}\u201cmy own ${CANARY}`,
    `${before}\`\`\`my own ${CANARY}\`\`\` then`,
  ]),
]

const LOGINS = [
  `docker login -u bob \\\n  -p ${CANARY} host.test`,
  `docker \\\n  login host.test \\\n  -p ${CANARY}`,
  `docker login -u bob -p \\\n  ${CANARY}`,
  ...['nerdctl', 'oc', 'buildah', 'skopeo'].flatMap(tool => [`${tool} login -u bob -p ${CANARY} host.test`, `${tool} login host.test -p${CANARY}`]),
  ...['mongosh', 'mongodump', 'mysqlcheck', 'mysqlimport', 'mysqlsh', 'mysqlpump'].flatMap(tool => [`${tool} -u root -p${CANARY} main`, `${tool} -u root -p ${CANARY}`]),
  `fetch -u ${'long-name.'.repeat(25)}:${CANARY} a.test`,
  `fetch -u admin\\:${CANARY} a.test`,
  `sshpass -vp ${CANARY} ssh a@host`,
  `sshpass -vp${CANARY} ssh a@host`,
  ...['--proxy-user ', '--proxy-user=', '-U ', '-U', '--user \\\n  ', '-sU '].flatMap(flag => [`fetch ${flag}admin:${CANARY} https://a.test`, `fetch ${flag}"admin:my ${CANARY}" https://a.test`]),
  ...['-u ', '-su ', '-sNu ', '-u', '-su', '-sNu'].flatMap(flag => [
    `fetch ${flag}admin:${CANARY} a.test`,
    `fetch ${flag}:${CANARY} a.test`,
    `fetch ${flag}${CANARY}: a.test`,
    `fetch ${flag}"a b:${CANARY}" a.test`,
    `fetch ${flag}'a b:my ${CANARY}' a.test`,
    `fetch ${flag}"a b":${CANARY} a.test`,
  ]),
]

const ABOUT_THEN_VALUE = [
  ...['for staging', 'for bob', 'for CI', 'of root', '#2', '2', 'to use', 'to prod', 'to log in', 'on the old box', "for bob's laptop", 'for `bob`', 'for dev and prod', 'for https://a.test/x', 'for staging (new)', 'staging env', 'on staging2'].flatMap(about =>
    ['password', 'token', 'DB_PASSWORD', 'api key'].flatMap(name => [': ', ' = ', '='].map(sign => `${name} ${about}${sign}${CANARY}`)),
  ),
  ...['password', 'client secret', 'credentials', 'passphrase'].map(name => `${name} for staging: correct horse ${CANARY}`),
  `**password for staging:** ${CANARY}`,
  `password for staging:\n  ${CANARY}`,
  `password for staging: "my ${CANARY}"`,
  `password for bob = "my ${CANARY}"`,
  `{"password for staging": "${CANARY}", "port": 80}`,
]

const SYMBOL_KEYS = [
  `config[:password] = "${CANARY}"`,
  `params[:token]=${CANARY}`,
  `config[:db][:password] = "my ${CANARY}"`,
  `config["db"][:api_key] ||= '${CANARY}'`,
  `config[:password]: ${CANARY}`,
]

const SPAN_THEN_MORE = [
  ...['`whoami`', '`id -un`', '\u201cbob\u201d', '\u2018bob\u2019'].flatMap(user => ['-u ', '-u', '--user ', '-su '].flatMap(flag => [`fetch ${flag}${user}:"my ${CANARY}" a.test`, `fetch ${flag}${user}:'my ${CANARY}' a.test`, `fetch ${flag}${user}:my\\ ${CANARY} a.test`])),
  ...['deploy --password ', 'mysql -p', 'docker login -p ', 'sshpass -p ', 'password=', 'The password is '].flatMap(before => [`${before}\`a\`"my ${CANARY}" main`, `${before}\`a\`\`b ${CANARY}\` main`, `${before}\u201ca\u201d'my ${CANARY}' main`]),
]

for (const said of [...NAME_SIGN_VALUE, ...LOGINS, ...ABOUT_THEN_VALUE, ...SYMBOL_KEYS, ...SPAN_THEN_MORE])
  test(`hides the secret in ${JSON.stringify(said)}`, () => {
    const shown = redact(said)
    expect({ shown, isLeaked: shown.includes(CANARY) }).toEqual({ shown, isLeaked: false })
    expect(redact(shown)).toBe(shown)
  })

const KEPT = [
  'Second pass: fix the lint errors',
  "Second pass: don't break the lint",
  '**Second pass:** fix the lint errors',
  'First-pass: re-run the tests, then ship',
  'Second pass (lint): fix the errors',
  'Check that tests pass: unit, live',
  'Design tokens: update the colours',
  'Pin: keep the row fixed',
  'Secrets: hide them everywhere',
  'Secret: move it to the vault',
  'Cookies: fix the consent banner',
  'API keys: rotate them weekly',
  'JWT: refresh it on login',
  'License keys: add the form',
  'Token for CI: rotate it weekly',
  'Add a secret for staging: store it in the vault',
  'Second pass for the lint: fix the errors',
  'Tests pass on main: 131 of 131',
  'Fix auth for admins: add a role check',
  'Fix the password reset page: move the button',
  'Token parsing in the reader: 12 tests pass',
  'Split tokens by key=value',
  'Pass: fix the bug',
  'Tokens: make them work',
  'Second pass: make sure that they work',
  'config[:theme] = dark',
  'const [token, :other] = x',
  'Rename hvs.short to other',
  'Second pass: fix the lint (all of it) \u2014 then ship\u2026',
  'Second pass: fix the lint errors\nThen ship it',
  'Add --user flag',
  'Fix --user flag: accept names',
  'sort -u names',
  'psql -U postgres main',
  'git push -u origin main',
  'wget -u https://a.test/page',
  'Run mysqlcheck -p on the backup',
  'Split key=value pairs',
  'Set cache_key=users and PUBLIC_KEY=none',
  'const [token, setToken] = useState()',
  'Make validateToken(req) => boolean',
  'Call hf_hub_download first',
]

for (const said of KEPT)
  test(`keeps the words of ${JSON.stringify(said)}`, () => {
    expect(redact(said)).toBe(said)
  })

test('a weak name still hides one word, or words with a digit or a symbol', () => {
  for (const name of ['pass', 'Pin', 'token', 'tokens', 'secret', 'Secrets', 'API key'])
    for (const covered of ['swordfish', 'swordfish\nport', `my ${CANARY}`, 'my sword_fish', '"my swordfish"', 'swordfish, host: db', 'aBcDeFgHiJ kLmNoPqR'])
      expect({ name, covered, isLeaked: /swordfish|sword_fish|hunter2|aBcD/.test(redact(`${name}: ${covered}`)) }).toEqual({ name, covered, isLeaked: false })
  for (const name of ['password', 'passwd', 'passphrase', 'passcode', 'client_secret']) expect(redact(`${name}: correct horse battery`)).toBe(`${name}: [hidden]`)
})

test('letter groups of one length after a weak name are hidden', () => {
  for (const name of ['pass', 'Pin', 'token', 'Secrets', 'API key', 'JWT', '**cookie**', 'token for CI'])
    for (const groups of ['abcd efgh ijkl mnop', 'Abcd Efgh Ijkl Mnop', 'abcd  efgh  ijkl  mnop.', 'abcd-efgh ijkl-mnop', 'my abcd efgh ijkl mnop', 'abcd efgh ijkl mnop for bob', 'abcde fghij klmno', 'abcdef ghijkl mnopqr', 'abc def ghi jkl'])
      expect(redact(`${name}: ${groups}`)).toBe(`${name}: [hidden]`)
})

test('a name like a key hides any phrase', () => {
  for (const name of ['secret key', 'Private key', 'client secret', 'Client Secret', 'client-secret', 'SERVICE_KEY', 'API_KEY', 'ARROW_KEY', 'credential', 'Credentials', 'passkey', 'service key', 'encryption key'])
    for (const phrase of ['correct horse battery', 'rotate it weekly']) expect(redact(`${name}: ${phrase}`)).toBe(`${name}: [hidden]`)
})

test('words between a name and its sign stay', () => {
  expect(redact(`password for staging: ${CANARY}`)).toBe('password for staging: [hidden]')
  expect(redact(`password to use: ${CANARY}`)).toBe('password to use: [hidden]')
  expect(redact(`token for CI=${CANARY} then ship it`)).toBe('token for CI=[hidden] then ship it')
  expect(redact(`fetch -u \`whoami\`:"my ${CANARY}" a.test`)).toBe('fetch -u [hidden] a.test')
})

const PASSPHRASE_NAMES = ['passphrase', 'SSH_PASSPHRASE', 'sshPassphrase', 'Pass phrase', '**passphrase**', '"passphrase"', 'bearer passphrase']
const WORDS_BEFORE_THE_SIGN = ['', ' to use for staging', ' for the old box, the one in the hall', ' that all of us have used since last year', ' (staging)', ' "staging"', " on bob's laptop", ' is now', '?', ' below. Value']
const PASSPHRASE_VALUES = [
  'correct horse HELD',
  'correct and the horse, for HELD; HELD',
  'correct, horse: HELD HELD',
  'correct = HELD horse HELD',
  "correct don't HELD HELD",
  '[hidden] horse HELD',
  ...['""', "''", '``', '\u201c\u201d', '\u2018\u2019'].flatMap(([open, close]) => [`${open}correct horse HELD${close}`, `${open}correct${close} horse HELD`, `${open}correct\nhorse HELD${close}`]),
  'my `correct\nhorse HELD`',
  '\n  correct horse HELD',
  '|\n  correct horse HELD',
]

for (const name of PASSPHRASE_NAMES)
  test(`no word after the sign of ${name} shows, whatever stands before the sign`, () => {
    for (const between of WORDS_BEFORE_THE_SIGN)
      for (const sign of ['=', ': ', ' => ', ':** '])
        for (const value of PASSPHRASE_VALUES) {
          const said = `The ${name}${between}${sign}${value}`
          const shown = [redact(said), redact(redact(said))]
          expect({ said, shown, isLeaked: /correct|horse|HELD/.test(shown.join(' ')) }).toEqual({ said, shown, isLeaked: false })
        }
  })

test('a passphrase whose name and sign are split over lines hides the words after the sign', () => {
  for (const words of ['passphrase to use =', 'passphrase to use for staging :', 'The SSH_PASSPHRASE for the old box =', 'pass phrase ='])
    for (const gap of ['\n', '\n  ', ' \n', '\r\n']) for (const value of ['correct horse HELD', '"correct horse HELD"']) {
      const said = `${words.replaceAll(' ', gap)} ${value}`
      const shown = [redact(said), closingPart(said)]
      expect({ said, shown, isLeaked: /correct|horse|HELD/.test(shown.join(' ')) }).toEqual({ said, shown, isLeaked: false })
    }
})

test('a tag or a fence that opens after a secret name hides what it holds', () => {
  for (const before of ['password: ', 'password for staging: ', 'password=', '**password:** ', '"password": ', 'Authorization: ', 'Authorization=', 'The password is ', 'The password is: ', 'use token ', 'deploy --password ', 'passphrase for staging: '])
    for (const [open, close] of [['<code>', '</code>'], ['<pre lang="x">', '</pre>'], ['<details><summary>Show</summary>', '</details>'], ['<b>a</b> <code>', '</code>'], ['<<EOF', 'EOF'], ['```', '```'], ['```text', '```'], ['````\n```', '````'], ['~~~', '~~~'], ['~~~~sh', '~~~~'], ['`', '`']] as const)
      for (const held of [`\nBasic ${CANARY}\n`, `\n\nfirst\n${CANARY}\n`, `first\n${CANARY}\n`, ...(open.startsWith('<') ? [`my ${CANARY}`] : [])])
        for (const end of [close, ...(held.includes('\n') ? [''] : []), `${close}\nAll merged.`]) {
          const said = `${before}${open}${held}${end}`
          const shown = [redact(said), closingPart(said)]
          expect({ said, shown, isLeaked: shown.join(' ').includes(CANARY) }).toEqual({ said, shown, isLeaked: false })
        }
  for (const before of ['password: see ', 'password = here ', 'Authorization: Basic ', 'The password is below ', 'passphrase for staging: my '])
    for (const open of ['<code>', '<details><summary>Show</summary>', '```', '````text', '~~~'])
      expect({ before, open, isLeaked: redact(`${before}${open}\n${CANARY}\n`).includes(CANARY) }).toEqual({ before, open, isLeaked: false })
  expect(redact('port: 80\npassword: <code>abc</code>\nhost: a')).toBe('port: 80\npassword: [hidden]')
})

test('a value held by a tag that names a secret is hidden, and the tags stay', () => {
  for (const [open, close] of [['<password>', '</password>'], ['<api_key type="live">', '</api_key>'], ['<wsse:Password>', '</wsse:Password>']] as const)
    for (const held of [CANARY, `\n  ${CANARY}\n`, `my ${CANARY}`, `<![CDATA[a<${CANARY}]]>`]) expect(redact(`<user>bob</user>${open}${held}${close} and restart`)).toBe(`<user>bob</user>${open}[hidden]${close} and restart`)
  for (const cut of ['', '</pass', '</user>']) expect(redact(`<password>${CANARY}${cut}`)).toBe(`<password>[hidden]${cut}`)
  for (const held of [`<b>${CANARY}</b>`, `<value>\n  ${CANARY}\n</value>`]) expect(redact(`<password>${held}</password> and restart`)).toBe('<password>[hidden]</password> and restart')
  for (const open of [`\n${CANARY}`, `\n  ${CANARY}`, `!${CANARY}`, `(${CANARY}`, `my ${CANARY}`, '-abcdef', '-12', '-a b', '*abc def', '&abcdef', '**abcdef**', '_abcdef', 'sesame']) expect(redact(`<password>${open}\nnext`)).toBe('<password>[hidden]\nnext')
  for (const sign of ['*', '&', '*\u2019', "*'", '*.']) expect(redact(`<User>bob<Password>${sign}sesame`)).toBe('<User>bob<Password>[hidden]')
  for (const held of [`DB_PASSWORD=Zq7<9${CANARY}`, `set password: "Zq7<${CANARY}"`]) expect(redact(`Replace <token>, then ${held}`)).not.toContain(CANARY)
  for (const said of ['Run login <user> <password> <host>', "The **<token>**'s value is yours", 'Should I change `parse(vector<Token>&)` to take a pointer?', 'Pass a std::function<void(vector<Token>&)> callback here', '**Fill in *<token>*.** Then restart', 'She said \u201cReplace **<token>**.\u201d Should I do that now?', '["**<token>**"] is the list now', '~~Fill in **<token>**.~~ Done', 'The <password> part is yours to fill in, then <b>save</b>', '<password></password> is empty', '<password> </password> is empty', 'Should I return `Promise<Token>`, or keep the string?', 'It reads <password>. All merged.', 'A <token>-based login works', 'Should I replace **<token>** now?', 'Replace \u201c<token>\u201d now', 'It takes a vector<Token>& now', 'Are the <token>s\u2019 names right?', 'Should I fill in the <password>s now?', 'Should I replace \u2018**<token>**\u2019 in the file?', 'The *<token>*\u2019s value is yours', 'Replace _<token>_ and ~~<token>~~ now']) expect(redact(said)).toBe(said)
})

test('a value after a secret flag is hidden when it starts like the word key', () => {
  expect(redact('deploy --secret keyboardcat --port 80')).toBe('deploy --secret [hidden] --port 80')
})

test('a secret tag that ends in a hidden command hides its first line and keeps the words after it', () => {
  for (const last of ['curl -u admin:pw', 'mysql -pabc', 'Authorization: abc', 'token=abc', '"password": abc']) {
    for (const more of ['', 'All merged.\n'.repeat(1500)]) {
      expect({ last, shown: redact(`<password>\nplum orchard\n${last}</password>\nThen go.\n${more}`) }).toEqual({ last, shown: expect.stringMatching(/^<password>\[hidden\](?:<\/password>)?\nThen go\./) })
    }
  }
})

test('a tag that opens and closes inside a hidden command closes no tag before it', () => {
  for (const command of ['curl -u admin:<token>abc</token> https://a.test', 'mysql -u root -p<token>abc</token>', 'git clone https://bot:<token>abc</token>@a.test/o/r.git', 'DB_PASSWORD=<token>abc</token>']) {
    const said = `The <token> field is empty.\nShould I merge the cart fix now?\nTo retry, run: ${command}`
    expect({ command, shown: redact(said) }).toEqual({ command, shown: expect.stringContaining('The <token> field is empty.\nShould I merge the cart fix now?\n') })
    expect(redact(`<token>\nplum\n${command}\ngrape\n</token>\nAll done.`)).toMatch(/^<token>\[hidden\](?:<\/token>)?(?:\nAll done\.)?$/)
  }
  expect(redact('<secret>\nplum\n<secret key>abc</secret key>\ncurl -u admin:pw</secret>\nAll done.')).not.toContain('plum')
})

test('a login command that ends in a nested tag leaves no line of the outer tag in view', () => {
  for (const last of ['curl -u admin:pw', 'mysql -pabc', 'Authorization: abc']) {
    for (const outerEnd of ['</password>', 'curl -u admin:pw</password>']) {
      const said = `<password>\na\n<password>\nb\n${last}</password>\nplum orchard\n${outerEnd}\nThen go.`
      expect({ last, shown: redact(said) }).toEqual({ last, shown: expect.stringMatching(/^<password>\[hidden\](?:<\/password>)?\nThen go\.$/) })
    }
  }
})

test('a secret tag that starts where a hidden command ends stays hidden', () => {
  for (const command of ['curl -u admin:pw', 'mysql -pabc', 'Authorization: abc']) {
    for (const [open, close] of [['<password>\n', '\n</password>'], ['<token type="x">', '</token>'], ['<api key>', '</api key>']]) {
      const shown = redact(`<password>${command}</password>${open}plum orchard${close}\nThen go.`)
      expect({ command, open, isLeaked: shown.includes('plum') }).toEqual({ command, open, isLeaked: false })
    }
  }
})

test('a tag end inside a quoted login value never closes the secret tag around it', () => {
  for (const command of [`mysql -p'x</password>y'`, `mysql -p"</password>"`, `curl -u 'admin:x</password>y'`]) {
    for (const more of ['', 'All merged.\n'.repeat(1500)]) {
      const said = `<password>\nfig\n${command}\nplum orchard\n</password>\nThen go.\n${more}`
      expect({ command, shown: redact(said) }).toEqual({ command, shown: expect.stringMatching(/^<password>\[hidden\]<\/password>\nThen go\./) })
      expect({ command, isLeaked: closingRead(said).said.includes('plum') }).toEqual({ command, isLeaked: false })
    }
  }
})

test('a quoted tag end leaves the secret tag open when its own end is in a later command or the name is said again', () => {
  for (const [said, shown] of [
    [`<secret>\n<password>\nmysql -p'x</secret>y'\nplum\n</password>\ncurl -u admin:pw</secret>\nThen go.`, 'Then go.'],
    [`<password>\nfig\nmysql -p'x</password>y'\nplum\ncurl -u admin:pw</password>\nThen <password>abc</password>.`, ''],
    [`<password>\nfig\nmysql -p'x</password>y'\nplum\nSet <password> here\n</password>\nThen go.`, 'Then go.'],
    [`<password>\nfig\nmysql -p'x</password>y'\nmysql -p'x</password>z'\nplum\nSet <password> here\n</password>\nThen go.`, 'Then go.'],
    [`<password>\nfig\ncurl -H "Authorization: Basic x</password>" https://a.test\nplum\nSet <password> here\n</password>\nThen go.`, 'Then go.'],
    [`Set <password> in the file.\n<token>\nmysql -p'x</token>y'\n<password>\ncurl -u admin:pw</password>\nplum\n</token>\nThen go.`, 'Then go.'],
    ['<password>\nplum\ncurl -u admin:pw</password>;\nmysql -p<password>abc</password>\nThen go.', 'Then go.'],
    [`<password>\nfig\nmysql -p'x</password>y'\nplum\ncurl -u admin:pw</password>\n<password>\ncurl -u 'admin:x</password>y'\n</password>\nThen go.`, 'Then go.'],
  ]) {
    for (const more of ['', `\n${'All merged.\n'.repeat(1500)}`]) {
      const all = `${said}${more}`
      for (const read of [redact(all), redactHead(all, 9000), redactUpTo(all, 4000, 30000), closingRead(all).said]) expect({ said, isLeaked: read.includes('plum') }).toEqual({ said, isLeaked: false })
      expect(redact(all)).toContain(shown!)
    }
  }
})

test('words between two secret tags stay when each tag ends in a command', () => {
  for (const after of [', and it worked.', ';', ')', '. It works.', '']) {
    const said = `I ran <password>curl -u admin:pw</password>${after}\nShould I merge the cart fix?\nThen I ran <password>curl -u admin:pw2</password>\nDone.`
    expect({ after, shown: redact(said) }).toEqual({ after, shown: expect.stringContaining('\nShould I merge the cart fix?\nThen I ran ') })
  }
})

test('words after a quoted secret tag stay', () => {
  for (const mark of ['`', '"', "'"]) {
    const [first, last] = ['abc', 'def'].map(value => `${mark}<password>${value}</password>${mark}`)
    for (const more of ['', 'All merged.\n'.repeat(1500)]) {
      const said = `I set ${first} in the config.\nShould I merge the cart fix now?\n${more}The new file has ${last} in it.\nWhich store is next?`
      expect({ mark, shown: redact(said) }).toEqual({ mark, shown: expect.stringContaining('Should I merge the cart fix now?\n') })
      expect({ mark, read: closingRead(said) }).toEqual({ mark, read: { said: expect.stringContaining('Which store is next?'), isMissingWords: false } })
    }
    const nearTheCut = `${'All merged.\n'.repeat(660)}Use ${first} here. Should I merge now?\n${'All merged.\n'.repeat(800)}`
    expect({ mark, shown: redact(nearTheCut) }).toEqual({ mark, shown: expect.stringContaining('Should I merge now?') })
    const mentioned = `The parser reads ${first} fine.\nShould I merge the cart fix now?\nIt still fails on a lone ${mark}</password>${mark} tag.`
    expect({ mark, shown: redact(mentioned) }).toEqual({ mark, shown: expect.stringContaining('Should I merge the cart fix now?') })
  }
})

test('a placeholder with a space in a login command takes no words of a long message with it', () => {
  for (const [placeholder, name] of [['password here', 'password'], ['token from the vault', 'token'], ['api key', 'api key'], ['password name="x"', 'password']]) {
    for (const command of ['curl -u admin:', 'mysql -u root -p', 'docker login -u me -p ']) {
      const said = `Run ${command}<${placeholder}> first.\nThen fix the cart test.\n${'All merged.\n'.repeat(1500)}The file has <${name}>abc</${name}> in it.\nWhich store is next?`
      expect({ placeholder, command, shown: redact(said) }).toEqual({ placeholder, command, shown: expect.stringContaining('Then fix the cart test.\nAll merged.') })
      expect({ placeholder, command, read: closingRead(said) }).toEqual({ placeholder, command, read: { said: expect.stringContaining('Which store is next?'), isMissingWords: false } })
    }
  }
})

test('a secret tag with a hidden attribute stays hidden when a cut runs through its last command', () => {
  for (const open of ['<password key="abc123xyz">', '<token secret="abc123xyz">']) {
    for (const last of ['mysql -p"abc', 'Authorization: abc']) {
      const name = open.slice(1, open.indexOf(' '))
      const cut = `${open}\nplum orchard\n${'y'.repeat(7998 - open.length - 14 - last.length)}\n${last} https://a.test\n</${name}>`
      expect({ open, last, isLeaked: redact(cut).includes('plum') }).toEqual({ open, last, isLeaked: false })
    }
  }
})

test('a placeholder in a login command opens no secret tag for a tag end named later', () => {
  for (const name of ['password', 'token', 'api key']) {
    for (const command of ['mysql -u root -p', 'curl -uadmin:', 'docker login -u me -p ']) {
      for (const [before, after] of [['Run ', ' first.\n'], ['Run `', '` first.\n'], ['Run `', '`. '], ['<b>Run:</b>\n', '\n'], ...[' ', '@a.test ', '/main ', '|sh ', '.,;:!?)]}*_`""\'\' '].map(mark => ['Run ', `${mark}first. `])]) {
        const said = `${before}${command}<${name}>${after}Should I merge now? The parser fails on a lone </${name}> tag.`
        expect({ said, shown: redact(said) }).toEqual({ said, shown: expect.stringContaining('Should I merge now? The parser fails on a lone ') })
        expect({ said, read: closingRead(said) }).toEqual({ said, read: { said: expect.stringContaining('Should I merge now?'), isMissingWords: false } })
      }
    }
  }
})

test('words between a login placeholder and a tag end on a later line stay, whatever follows the placeholder', () => {
  for (const [name, login] of [
    ['token', '`curl -u <token>:x-oauth-basic https://api.a.test/user`'],
    ['access-key', '`curl -u <access-key>:<secret-key> https://s3.a.test/x`'],
    ['token', 'git clone https://<token>:x-oauth-basic@a.test/a/b'],
    ['token', 'git clone https://<token>@a.test/a/b'],
    ['token', '{"authorization":"<token>"}'],
    ...['\u201d first', '\u2019 first', '\u2014it works', '\u2026', '`\u2019s dump', '`](docs/a.md)', '</code>', '<br>', '>dump.sql', '&& ls', ';ls'].map(after => ['password', `mysql -u root -p<password>${after}`]),
  ]) {
    const said = `Run ${login}.\nShould I merge now?\nThe parser fails on a lone </${name}> tag.`
    expect({ login, shown: redact(said) }).toEqual({ login, shown: expect.stringContaining('\nShould I merge now?\nThe parser fails on a lone ') })
    expect({ login, closing: closingRead(said).said }).toEqual({ login, closing: expect.stringContaining('Should I merge now?') })
  }
})

test('a secret tag after a finished login command stays hidden when the secret holds a backtick', () => {
  for (const command of ['docker login -u me -p', 'mysql -u root -p']) {
    const said = `Log in with \`${command}\`. The value is:\n<password>\n\`plum orchard\`\n</password>\nShould I merge now?`
    expect({ command, isLeaked: /plum|orchard/.test(redact(said)) }).toEqual({ command, isLeaked: false })
    expect({ command, isLeaked: /plum|orchard/.test(closingRead(said).said) }).toEqual({ command, isLeaked: false })
  }
})

test('a secret tag beside a finished login value stays hidden when its end is in a later command', () => {
  const said = '{"authorization":"abc"}<secrets>\nplum orchard\ncurl -u admin:pw</secrets>'
  expect(redact(said)).not.toContain('plum')
})

test('a tag named in a sentence never opens the secret tag that holds one of the same name', () => {
  for (const [name, outer] of [['token', 'secrets'], ['password', 'credentials']]) {
    for (const named of [`The \`<${name}>\` field was empty.`, `Set ${name}="<${name}>" in the file.`, `The ${name}: "<${name}>" is a sample.`, `Use { ${name}: '<${name}>', id: 1 }.`]) {
      const said = `${named}\n<${outer}>\n<${name}>abc</${name}>\nplum orchard\n</${outer}>\nThen go.`
      expect({ said, isLeaked: redact(said).includes('plum') }).toEqual({ said, isLeaked: false })
      expect({ said, isLeaked: closingRead(said).said.includes('plum') }).toEqual({ said, isLeaked: false })
    }
  }
})

test('words after a login placeholder stay when a long message is cut', () => {
  for (const login of ['mysql -u root -p<password>', '<code>mysql -u root -p</code><password>', 'curl -u <b>admin:</b><password>', 'curl -u "My User:<password>"']) {
    const said = `Run ${login} first.\nShould I merge now?\n${'The build is green.\n'.repeat(600)}The parser fails on a lone </password> tag.`
    expect({ login, isShown: redact(said).includes('Should I merge now?') }).toEqual({ login, isShown: true })
  }
})

test('a value with a space in a tag inside a login command is hidden', () => {
  for (const command of ['mysql -u root -p', 'curl -u admin:', 'curl -u admin:pw']) {
    for (const first of ['', '!', '.', '$', '(', '"', '\u00e9']) {
      const said = `Run ${command}<password>${first}plum orchard</password> now.`
      expect({ said, isLeaked: /plum|orchard/.test(redact(said)) }).toEqual({ said, isLeaked: false })
    }
  }
})

test('a secret tag beside the end of another stays hidden when a login command runs into it', () => {
  for (const command of ['curl -u admin:pw', 'mysql -pabc']) {
    const said = `<password>${command}</password><token>\nplum orchard\n</token>\nThen go.`
    expect({ command, isLeaked: redact(said).includes('plum') }).toEqual({ command, isLeaked: false })
  }
})

test('a tag name said earlier never opens the secret tag around a hidden command', () => {
  for (const name of ['token', 'password', 'x:password']) {
    const said = `Replace <${name}> in the file:\n<secret>\n<${name}>curl -u admin:pw</${name}>\nplum orchard\n</secret>\nThen go.`
    expect(redact(said)).toBe(`Replace <${name}> in the file:\n<secret>[hidden]</secret>\nThen go.`)
  }
})

test('a value in a secret tag that a cut runs through is hidden', () => {
  const long = `${CANARY} line\n`.repeat(2500)
  for (const open of ['<password>\n', '<password><b>', '<password>', '<password> ', '<password>(', '<password>\r', '<pass\u0000word>\n', '<\u001b[1mpassword>']) {
    expect(redact(`Use ${open}${long}</password>`)).not.toContain(CANARY)
    expect(redactUpTo(`Use ${open}${long}</password>`, 100, 30000)).not.toContain(CANARY)
    expect(closingPart(`Use ${open}${long}</password>\nAll merged.`)).not.toContain(CANARY)
  }
  const lines = `${CANARY} line\n`.repeat(20000)
  for (const [name, inside] of [['password', ''], ['api key', ''], ['private key', ''], ['password', '<password>a</password>\n'], ['password', '<password>\n'], ['password', '<password />\n'], ['secret key', '']] as const) {
    const farther = `Use <${name}>\n${lines}${inside}${lines}</${name}>`
    for (const shown of [redact(farther), redactUpTo(farther, 100, 30000), redactUpTo(farther, 15000, 80000)]) expect({ name, inside, isLeaked: shown.includes(CANARY) }).toEqual({ name, inside, isLeaked: false })
  }
  for (const [open, close] of [['<secret key>', '</secret>'], ['<secret keys>', '</secret keys>'], ['<secret key-1>', '</secret key-1>'], ['<aws_secret_access key>', '</aws_secret_access key>'], ['<token_signing key>', '</token_signing key>'], ['<api key> <password>', '</password></api>']]) expect(redact(`${open}\n${long}${close}`)).not.toContain(CANARY)
  expect(redact(`<password>\n<api-key>\n${long}</api-key></password>`)).toBe('<password>[hidden]</password>')
  for (const [open, close] of [['<api key>', '<password>'], ['<password>', '<api key>']].map(([outer, inner]) => [`${outer}\n${inner}\nplum orchard\n`, `${inner}${outer}`.replaceAll('<', '</')])) {
    for (const last of ['curl -u admin:pw', 'mysql -pabc', 'Authorization: abc', 'x\u001b[']) {
      const cut = `${open}${'y'.repeat(7999 - open!.length - last.length)}\n${last} https://a.test\n${close}`
      expect({ open, last, isLeaked: redact(cut).includes('plum') }).toEqual({ open, last, isLeaked: false })
    }
  }
  for (const said of ['Replace <token>. It returns Promise<Password>.\nsecret: |\n  <token>abc</token>\n  plum orchard\n', 'Replace <token> here: mysql -p"<token>abc</token> plum" and set <password>.\n']) {
    expect(redact(`${said}${'All merged.\n'.repeat(1500)}`)).not.toContain('plum')
  }
  for (const command of ['mysql -u root -p<password>', 'docker login -u me -p <token>', 'curl -u admin:<password> https://a.test', 'git clone https://bot:<token>@a.test/o/r.git']) {
    const said = `Run ${command} first.\nThen fix the cart test.\n${'All merged.\n'.repeat(1500)}<password>abc</password> <token>abc</token>\n`
    expect(redact(said)).toContain('Then fix the cart test.\nAll merged.')
  }
  const answer = `${'All merged.\n'.repeat(300)}Run mysql -u root -p<password> first.\n${'All merged.\n'.repeat(1500)}<password>abc</password>\nWhich store is next?`
  expect(closingRead(answer)).toMatchObject({ isMissingWords: false, said: expect.stringContaining('Which store is next?') })
  for (const held of ['curl -u admin:pw', 'Authorization: Bearer abc', 'mysql -pabc', 'abc']) {
    for (const later of ['', 'Run docker login -u me -p <token> first.\n']) {
      const closed = `The old file had <password>${held}</password> in it.\nThen fix the cart test.\n${later}${'All merged.\n'.repeat(1500)}<password>abc</password> <token>abc</token>\nWhich store is next?`
      expect({ held, later, shown: redact(closed) }).toMatchObject({ shown: expect.stringContaining('Then fix the cart test.\n') })
      expect({ held, later, said: closingRead(closed).said }).toMatchObject({ said: expect.stringContaining('Which store is next?') })
    }
  }
  for (const [placeholder, later] of [['<license key>', '<license>MIT</license>'], ['<api key>', '<api>v2</api>'], ['<secret key>abc</secret key>', '<secret>abc</secret>']]) {
    const said = `Replace ${placeholder} in the file.\nThen fix the cart test.\n${'All merged.\n'.repeat(1500)}${later}\n`
    expect(redact(said)).toContain('Then fix the cart test.\nAll merged.')
  }
  for (const placeholder of ['Replace <token> in the file.\n', 'Run login <user> <token>\n', 'Fill in <token><b>now</b>\n']) {
    const said = `${placeholder}${'All merged.\n'.repeat(1500)}`
    expect(redact(said)).toContain(`${placeholder}All merged.`)
    expect(closingPart(said)).toContain('All merged.')
  }
})

const COMPOSED_NAMES = ['password', 'token', 'DB_PASSWORD', 'client secret', '**password**', '"password"', 'Authorization']
const COMPOSED_FLAGS = ['--token ', '--password=', '--auth \\\n', 'fetch -u admin:', 'mysql -p', 'Authorization: Bearer ', 'postgres://a:']
const COMPOSED_BLOCKS = ['<code>', '<b>x</b> <code>', '<details><summary>Show</summary>\n', '```sh\n', '````\n', '~~~\n', '<<EOF\n', '|\n  ']
const COMPOSED_OPENERS = [...COMPOSED_BLOCKS, '', '', '"', "'", '`', '\u201c', '[hidden] ', '`x` ', '"x" ']
const COMPOSED_JOINS = [' ', '\n', '\n\n', ' \\\n', '. ', ' && ', '\n- ']
const COMPOSED_PLAIN = ['run the tests', '--x=y', 'port: 80', 'Ship it?', '<Login>', '`code`', "don't", '```\ncode\n```']

for (const seed of [7, 88, 4096])
  test(`seed ${seed}: secrets composed with flags, wraps, fences and tags never show`, () => {
    const below = seeded(seed)
    const pick = (list: readonly string[]): string => list[below(list.length)]!
    const words = (): string => Array.from({ length: 1 + below(3) }, () => CANARY).join(pick([' ', ', ', '\n', ' \\\n', ' and ', ': ']))
    const pieces = [
      () => pick(COMPOSED_PLAIN),
      () => `${pick(COMPOSED_FLAGS)}${CANARY}@a.test`,
      () => `${pick(COMPOSED_NAMES)}${pick([': ', '=', ' = '])}${pick(COMPOSED_BLOCKS)}${words()}`,
      () => `${pick(PASSPHRASE_NAMES)}${pick(WORDS_BEFORE_THE_SIGN).replace(/(?<!\.) /g, pick([' ', '\n', ' \\\n']))}${pick([': ', '=', ' => ', ':** '])}${pick(COMPOSED_OPENERS)}${words()}`,
    ]
    for (let run = 0; run < 1500; run += 1) {
      let said = ''
      for (let left = 1 + below(4); left > 0; left -= 1) said += `${pieces[below(pieces.length)]!()}${pick(COMPOSED_JOINS)}`
      const shown = [redact(said), closingPart(said), ...view({ ...EMPTY, ask: said, waits: 1, waitingOn: said }, false, 9).map(line => line.text)]
      expect({ seed, run, said, shown, isLeaked: shown.join(' ').includes(CANARY) }).toEqual({ seed, run, said, shown, isLeaked: false })
    }
  })

test('a tag or code beside a secret name with no sign keeps the words', () => {
  for (const said of ['Rename the token `foo` to bar', 'Read the token in `<Login>`.\nAll merged.', 'Use ```a``` for the token\nAll merged.']) expect(redact(said)).toBe(said)
})

test('a sentence about a passphrase with no sign after it keeps its words', () => {
  for (const said of ['Step 2: rotate the passphrase', 'fix(auth): ask for the passphrase again', 'Is the passphrase still right?', 'Enter the passphrase:', 'Rotate the passphrase before the deploy.\nThen: ship it']) expect(redact(said)).toBe(said)
  expect(redact('passphrase for staging = correct horse\nport: 80')).toBe('passphrase for staging = [hidden]')
  expect(redact('Fix the passphrase prompt: move the button\nShip it')).toBe('Fix the passphrase prompt: [hidden]')
})

test('a title cut to length keeps its words when it is read again', () => {
  const said = "Second pass: don't break the lint (all of it) - re-run the tests, then ship"
  for (let limit = 'Second pass: don break'.length; limit <= said.length; limit += 1) {
    const cut = clip(redact(said), limit)
    expect(redact(cut)).toBe(cut)
  }
})

test('a value in backticks leaves the words around it', () => {
  expect(redact('Set `token=abc` and `run`')).toBe('Set `token=[hidden] and `run`')
  expect(redact('password=`my own` then `run`')).toBe('password=[hidden] then `run`')
  expect(redact('`password=` is required, see `docs`')).toBe('`password=[hidden] is required, see `docs`')
})

test('masks a key block whose lines are short', () => {
  const block = (end: string): string => `${DASHES}BEGIN PGP PRIVATE KEY BLOCK${DASHES}\n\n${CANARY}\n${end}`
  expect(redact(`log\n${block(`${DASHES}END PGP PRIVATE KEY BLOCK${DASHES}`)}\nlog`)).toBe('log\n[hidden]\nlog')
  expect(redact(block(''))).toBe('[hidden]')
  expect(redact(`${CANARY}\n${DASHES}END PGP PRIVATE KEY BLOCK${DASHES}`)).toBe('[hidden]')
})

const TOKENS: Record<string, string> = {
  runner: joined('gl', 'rt-', 'aBcDeFgHiJkLmNoPqRsT'),
  deploy: joined('gl', 'dt-', 'aBcDeFgHiJkLmNoPqRsT'),
  hub: joined('hf', '_', 'aBcDeFgHiJkLmNoPqRsTuVwXyZaBcDeFgH'),
  model: joined('sk-', 'ant-', MIXED.repeat(3)),
  host: joined('gh', 'o_', MIXED.repeat(4)),
  chat: joined('xo', 'xb-', MIXED.repeat(2)),
  cloud: joined('AK', 'IA', 'ABCDEFGH12345678'),
  web: joined('ey', 'J', MIXED, '.', MIXED, '.', MIXED),
  vault: joined('hv', 's.', 'aBcDeFgHiJkL'.repeat(2)),
  batch: joined('hv', 'b.', 'aBcDeFgHiJkL'.repeat(8)),
  recovery: joined('hv', 'r.', MIXED.repeat(9)),
  'cloud secret': joined('aBcDeFgHiJ', '/', 'K1LmNoP', '/', 'qRsTuVwXyZaBcDeFgHiJk'),
  hexadecimal: '0123456789abcdef'.repeat(3),
  unnamed: MIXED.repeat(5),
}

for (const [name, token] of Object.entries(TOKENS))
  test(`masks a bare ${name} token`, () => {
    expect(redact(`got ${token} back`)).toBe('got [hidden] back')
  })

test('everyday text and paths pass through untouched', () => {
  for (const text of ['npm run test -- login.test.ts', '/home/user/projects/sample-project/preview_tools/offline_studio_preview.py', 'shouldReconcileWhenUserAgentIsPresent()', '2 tests failed: login, logout'])
    expect(redact(text)).toBe(text)
})

test('a token cut by a length limit is masked or left out', () => {
  const token = TOKENS['host']!
  const said = `${'x '.repeat(3990)}${token} tail of the sentence.`
  expect(redact(said)).not.toContain(token.slice(0, 12))
  expect(closingPart(`${'word '.repeat(2000)}\nerror: ${token}`)).toBe('error: [hidden]')
})

test('a long run of secret words is scanned quickly', () => {
  const started = Date.now()
  redact('token'.repeat(1600))
  expect(Date.now() - started).toBeLessThan(1000)
})

test('huge input is bounded before any pattern reads it', () => {
  const started = Date.now()
  redact('<a>'.repeat(400_000))
  for (const length of [20_000, 400_000]) closingPart('<a>\n'.repeat(length))
  expect(Date.now() - started).toBeLessThan(2000)
  closingPart('password "a\\'.repeat(100_000))
  expect(Date.now() - started).toBeLessThan(3000)
  expect(closingPart(`${'x '.repeat(4500)}\nlast line`)).toBe('last line')
  expect(closingPart('x '.repeat(4500))).toBe('')
})

test('a long message is hidden before it is cut, so a value never loses its name', () => {
  const work = 'line of work\n'.repeat(1300)
  for (const opening of [`password:\n  ${CANARY}`, `The password is\n${CANARY}`, `API key:\n${CANARY}`, `Authorization:\nBasic ${CANARY}`])
    for (const next of ['', 'password: "open\n'])
      for (const size of [8000, 16000])
        for (let extra = -60; extra < 30; extra += 5) {
          const said = `${work}${opening}\n${next}${work.slice(-size - extra)}`
          expect({ opening, next, size, extra, isLeaked: closingPart(said).includes(CANARY) }).toEqual({ opening, next, size, extra, isLeaked: false })
        }
  expect(closingPart(`${work}password: "open\nAll merged.`)).toContain('password: [hidden]')
})

test('a bare line of key material is masked', () => {
  const line = joined(MIXED.repeat(2), 'kLmNoP/QrStUv+WxYz').repeat(2)
  expect(redact(`log\n${line}\nlog`)).toBe('log\n[hidden]\nlog')
})

test('decoration around a name does not uncover its secret', () => {
  expect(redact(`The **password** is ${CANARY} for now.`)).toBe('The **password** is [hidden] for now.')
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
const VALUE = 'Zq7Xw9Kp4Lm2'
const HALVES = ['Zq7Xw9', 'Kp4Lm2']

function seeded(seed: number): (limit: number) => number {
  let state = seed >>> 0
  return limit => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0
    return Math.floor((state / 4294967296) * limit)
  }
}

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

test('the start of a long text shows no part of a secret that the cut runs through', () => {
  const secrets = [`password=${VALUE}`, `git clone https://me:${VALUE.repeat(10)}@a.test/b`, 'gh' + `p_${VALUE.repeat(3)}`, VALUE.repeat(10)]
  for (const unit of ['echo ok\n', 'ok;', '{"a":1},'])
    for (const secret of secrets)
      for (let back = 0; back <= 160; back += 7) {
        const text = `${unit.repeat(1000).slice(0, 4000 - back)}${unit.at(-1)}${secret}\n${unit.repeat(1000)}`
        const shown = redactHead(text, 4000)
        expect({ unit, secret, back, isLeaked: HALVES.some(half => shown.includes(half)) }).toEqual({ unit, secret, back, isLeaked: false })
        expect(shown.length).toBeGreaterThan(2500)
      }
})

const HOSTILE = ['\u001b]', '\u009d', '\u001b[', '\u009b0', '\u001b\u001b[31m[', '\u001b[\u001b[31m32m', '\u0000', '\r', '\u0000--token\u0000', 'password:\r', 'TOKEN=a\u0000', '\u001b]8;;', 'a\u0000b ']

test('runs of openers, nested codes and control characters are masked quickly', () => {
  for (const unit of [...HOSTILE, '<token>', '<token> a', '<token b', '<token>x ', '<token>\n', `${'\u001b['.repeat(2000)}${'m'.repeat(2000)}`]) {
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

const WAYS: Record<string, (said: string) => string> = {
  redact,
  clean,
  closingPart,
  questionIn: said => questionIn(`${said}?`),
}

function expectHidden(said: string): void {
  for (const [way, shownBy] of Object.entries(WAYS)) expect({ way, said, isLeaked: shownBy(said).includes(CANARY) }).toEqual({ way, said, isLeaked: false })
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
  expect(redact(`private_key:\n${DASHES}BEGIN PRIVATE KEY-----\n${CANARY}\n-----END PRIVATE KEY-----\nport: 80`)).toBe('private_key:\n[hidden]')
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
  const units = [`token:${pad}\n${pad}"x`, `token${pad}:${pad}\n${pad}"x`, `token${pad}=${pad}\n${pad}'x`, `token:${pad}|\n`, `token${pad}`, 'token:\n"', 'token:\n', 'token: |', 'token: !a ', '!token: ', '&a ', 'token: # ', '- token:\n', 'token: x ', 'token: "a" ', 'token.', '--token ', 'token is ', 'token: x\n\n\n', '\u0000"a', 'token:\u0000"[hid\u0000den]\u0000][hi ', ' \n', '\u200d', '\u200b', 'token is now ', 'passphrase is now set to ', 'passphrase is a1 b2 ', 'passphrase ', 'passphrase:', 'passphrase=\n', 'passphrase a: `b ', 'passphrase a = \u2018b\n', 'passphrase\n', 'pass\n', 'token <a ', 'token: <a>\n', 'token <a></a> ', 'token `a ', 'authorization: `', 'docker login ', 'redis-cli ', '-uuuu ', 'auth ', 'auth.', '-auth', '-u=\\\n', '-u="', '-u ', '-U:', 'docker login \\\n', 'mysql \\\n', 'token=`', 'token=``a ', '`token: ` ', 'token=\u201c', 'a[token', "['a']['token']", 'token (', `token (x)${pad}`, 'pass: a b ', 'pass: a b\n', 'pass-a-', 'A_KEY: a b ', 'jwt', 'signing key ', '?a%5Bpass%5D=', 'password for ', 'password for a b c d ', 'token #2', 'token for a: ', 'token to use ', 'password a b c d ', 'pass: abcd ', 'pass: abcd efgh ijkl ', 'pass: abc-', 'a[:token', '-u `a b`:', '-u`a', '-u “a”', '--token `a`"b', '--token `a``', 'hvs.', `${DASHES}BEGIN PGP PRIVATE KEY BLOCK`]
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
