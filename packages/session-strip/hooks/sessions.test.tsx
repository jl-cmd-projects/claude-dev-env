import { expect, test } from 'claude-code/testing'

const HELD = { plugin: 'session-strip', key: 'sessions' } as const
const DONE = 'Fully done'
const ANOTHER = 'Waiting on: another session'
const DOCS = 'Waiting on: Fix the docs'
const CHILD = 'session_01Child123456789ABCDEFGH'
const OTHER = 'session_01Other23456789ABCDEFGHJ'
const LEAD = 'session_01Lead23456789ABCDEFGHJK'

const idle = {
  plugin: 'session-strip',
  component: 'AbovePrompt',
  props: { hasSurvey: false, isCollapsed: false, isWorking: false, maxRows: 20, bodyColumns: 80, scroll: { offset: 0, bodyRows: 20 }, view: {} },
  surface: 'desktop',
} as const

type Kit = Parameters<Parameters<typeof test>[1]>
type Call = { name: string; input: Record<string, unknown>; answer: string; isRefused?: boolean }

const row = (id: string, bucket: string) => `{"ccr":{"id":"${id}", "parent_session_id":"session_01Parent23456789ABCDEFGH", "status_bucket":"SESSION_STATUS_BUCKET_${bucket}"}}`
const create = (title: string): Call => ({ name: 'create_session', input: { title, prompt: title }, answer: row(CHILD, 'WORKING') })
const send = (to: string): Call => ({ name: 'send_message', input: { session_id: to, message: 'Merged.' }, answer: `Message delivered to ${to}` })
const status = (input: Record<string, unknown>): Call => ({ name: 'get_session', input, answer: row(String(input['session_id'] ?? 'session_01Self23456789ABCDEFGHJK'), 'COMPLETED') })
const archive: Call = { name: 'archive_session', input: { session_id: CHILD }, answer: `Archived ${CHILD}` }
const from = (session: string, words: string) => `<cross-session-message from-session="${session}">\n${words}\n</cross-session-message>`

function strip([$, on]: Kit) {
  let answered: Call = archive
  on('tool.call', () => (answered.isRefused ? { deny: answered.answer } : { result: {}, text: answered.answer }) as never)
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('turn.complete', () => ({ text: '' }))
  let isCleared = false
  on('session.end', (_, e) => {
    isCleared = true
    return { sessionId: e.sessionId }
  })
  on('state.get', HELD, async (_, e, next) => {
    const held = await next(e)
    return isCleared ? { value: { ...held.value, value: undefined } } : held
  })
  on('state.set', HELD, (_, e, next) => {
    isCleared = false
    return next(e)
  })
  on('classic.SessionStart' as never, (() => ({})) as never)
  on('classic.Stop' as never, (() => ({})) as never)
  on('model.classify' as never, ((_: unknown, e: { labels: string[] }) => ({ value: e.labels[0] })) as never)
  on('ui.render', ($, e) => {
    const { Box } = $.ui.resolve(e)

    return <Box />
  })
  return {
    async turn(said: string, calls: readonly Call[], running: readonly object[] = []) {
      await $.prompt.submit({ text: said } as never)
      await $.turn.start({ turnId: 't1', text: said } as never)
      for (const call of calls) {
        answered = call
        await $.tool.call({ tool: call.name === 'ReadNotifications' ? call.name : `mcp__remote_sessions__${call.name}`, ...call.input } as never)
      }
      await $.turn.complete({ answer: 'Everything is finished.', reason: 'answer' } as never)
      await $.classic.Stop({ background_tasks: running, session_crons: [] } as never)
    },
    async shows(words: string) {
      const ui = await $.ui.mount(idle)
      expect(await ui.find({ type: 'Text', text: new RegExp(words) })).toBeDefined()
      await ui.unmount()
    },
  }
}

test('a session this one started is named by its title', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn('fix it all', [create('Fix the docs')])
  await shows(DOCS)
})

test('a session title that looks secret is not shown', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn('sign in', [create('Sign in with password=fake-hunter2')])
  await shows(ANOTHER)
  await turn('sign in', [create(`Sign in with fake-hunter2 ${'and look around '.repeat(6)}, it is the password`)])
  await shows(ANOTHER)
})

test('work sent to a session is waited on', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn('fix it all', [send(OTHER)])
  await shows(ANOTHER)
})

test('the wait ends when that session answers, and starts again with more work', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn('fix it all', [create('Fix the docs')])
  await turn(from(CHILD, 'The docs are merged.'), [])
  await shows(DONE)
  await turn('one more page', [send(CHILD)])
  await shows(DOCS)
})

test('the wait lasts through a message from somewhere else', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn('fix it all', [create('Fix the docs')])
  await turn(from(LEAD, `How is ${CHILD}?`), [])
  await shows(DOCS)
})

test('the wait ends when its status says it is over', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn('fix it all', [create('Fix the docs'), status({ session_id: CHILD })])
  await shows(DONE)
})

test('the wait ends when the session is archived', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn('fix it all', [create('Fix the docs'), archive])
  await shows(DONE)
})

test('a report to the session that asked for the work is not waited on', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn(from(LEAD, `Rebuild checkout, then report to ${LEAD}.`), [send(LEAD)])
  await shows(DONE)
})

test('a report to the session that started this one is not waited on', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn('fix it all', [status({}), send('session_01Parent23456789ABCDEFGH')])
  await shows(DONE)
})

test('a report the person asks for is not waited on', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn(`rebuild checkout, then report to ${LEAD}`, [send(LEAD)])
  await shows(DONE)
})

test('a report the person asks for in other words is not waited on', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn(`rebuild checkout and tell ${LEAD} when it is merged`, [send(LEAD)])
  await shows(DONE)
})

test('work sent to a session another one only mentioned is waited on', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn(from(LEAD, 'Ship checkout. The endpoint is owned by session_01Sibling23456789ABCDEFG, ask it.'), [send('session_01Sibling23456789ABCDEFG')])
  await shows(ANOTHER)
})

test('work sent to the parent of a session it looked up is waited on', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn('fix it all', [status({ session_id: OTHER }), send('session_01Parent23456789ABCDEFGH')])
  await shows(ANOTHER)
})

test('the wait ends when the answer arrives among the notifications', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn('fix it all', [create('Fix the docs'), { name: 'ReadNotifications', input: {}, answer: from(CHILD, 'The docs are merged.') }])
  await shows(DONE)
})

test('the wait ends when the session is interrupted', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn('fix it all', [create('Fix the docs'), { ...archive, name: 'interrupt_session' }])
  await shows(DONE)
})

test('the wait follows the status in a list of sessions', async (...kit) => {
  const { turn, shows } = strip(kit)
  const list = (bucket: string): Call => ({ name: 'list_sessions', input: {}, answer: `[${row(OTHER, 'WORKING')},${row(CHILD, bucket)}]` })
  await turn('fix it all', [create('Fix the docs'), list('COMPLETED')])
  await shows(DONE)
  await turn('look again', [list('WORKING')])
  await shows(DOCS)
})

test('work a session was refused is not waited on', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn('fix it all', [{ ...send(OTHER), isRefused: true }])
  await shows(DONE)
})

test('work handed to a session next to the word report is waited on', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn(`read the bug report and hand it to ${OTHER} to fix`, [send(OTHER)])
  await shows(ANOTHER)
})

test('a session told what to do is waited on', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn(`tell ${OTHER} that it should fix the docs`, [send(OTHER)])
  await shows(ANOTHER)
})

test('a session that got a report is waited on once the person has it do work', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn(`rebuild checkout and report the result to the lead session (${OTHER})`, [send(OTHER)])
  await shows(DONE)
  await turn(`now have ${OTHER} fix the docs`, [send(OTHER)])
  await shows(ANOTHER)
})

test('a session started with nothing to do is not waited on', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn('open a session', [{ ...create('Fix the docs'), input: { title: 'Fix the docs' } }])
  await shows(DONE)
})

test('an answer the person asks for goes to a session that wrote first, and is not waited on', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn(from(LEAD, 'Which pull request has the fix?'), [])
  await turn(`reply to ${LEAD} with the link`, [send(LEAD)])
  await shows(DONE)
})

test('a report to a session that did earlier work is not waited on', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn('fix it all', [send(OTHER)])
  await turn(from(OTHER, 'The docs are merged.'), [])
  await turn(`rebuild checkout, then report to ${OTHER}`, [send(OTHER)])
  await shows(DONE)
})

test('a report to a session named by its link or as code is not waited on', async (...kit) => {
  const { turn, shows } = strip(kit)
  await turn(`rebuild checkout, then report to https://claude.ai/code/${LEAD}`, [send(LEAD)])
  await shows(DONE)
  await turn(`rebuild checkout, then report to [the lead](https://claude.ai/code/${LEAD})`, [send(LEAD)])
  await shows(DONE)
  await turn(`rebuild checkout and tell \`${OTHER}\` when it is merged`, [send(OTHER)])
  await shows(DONE)
})

test('stopping the background work leaves work in another session on the waiting line', async (...kit) => {
  const { turn, shows } = strip(kit)
  const [$] = kit
  await turn('fix it all', [create('Fix the docs')], [{ id: 'b1', type: 'shell', status: 'running', description: 'Run the slow build' }])
  await shows('Waiting on: Run the slow build · Fix the docs')
  const text = '<task-notification>\n<task-id>b1</task-id>\n<status>killed</status>\n</task-notification>'
  await $.session.append({ origin: { kind: 'engine' }, message: { role: 'user', content: [{ type: 'text', text }] } } as never)
  await shows(DOCS)
})

test('work in another session is still waited on in the turns after /clear', async (...kit) => {
  const { turn, shows } = strip(kit)
  const [$] = kit
  await turn('fix it all', [create('Fix the docs')])
  await $.session.end({ reason: 'clear', sessionId: 's' } as never)
  await $.classic.SessionStart({ source: 'clear' } as never)
  await turn('add two and two', [])
  await shows(DOCS)
  await turn(from(CHILD, 'The docs are merged.'), [])
  await shows(DONE)
})

test('work in another session is not waited on in a different chat opened with /resume', async (...kit) => {
  const { turn, shows } = strip(kit)
  const [$] = kit
  await turn('fix it all', [create('Fix the docs')], [{ id: 'b1', type: 'shell', status: 'running', description: 'Run the slow build' }])
  await shows('Waiting on: Run the slow build · Fix the docs')
  await $.session.end({ reason: 'resume', sessionId: 's' } as never)
  await $.classic.SessionStart({ source: 'resume' } as never)
  await shows('Waiting on: Run the slow build$')
})
