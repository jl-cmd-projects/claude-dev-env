import assert from 'node:assert/strict'
import { describe, test } from 'node:test'

import { FINISHED, LEFT } from '../hooks/strip.ts'
import { until } from './session.mjs'
import { ask, bash, calls, says, stage, todos } from './stage.mjs'

const CANARY = 'Zq7canary'
const STEP = `log in with password=${CANARY}`
const sent = request => JSON.stringify(request)
const isSmall = request => (request.tools?.length ?? 0) <= 1
const isJudging = request => isSmall(request) && sent(request).includes(LEFT)

async function askedOfTheSmallModel(set) {
  await until('the small model to read the closing message', () => set.model.asked.some(isJudging))
  return set.model.asked.filter(isSmall).map(sent)
}

describe('live desktop: a secret shows as [hidden]', { concurrency: 4 }, () => {
  test('a password in a step and in the closing message reaches neither the row nor the small model', async t => {
    const set = await stage(t, { planTool: true, allow: 'mcp__ccd_turn__update_plan' })
    const plan = { name: 'mcp__ccd_turn__update_plan', input: { items: [{ content: STEP, status: 'in_progress' }] } }
    const closing = set.held({ say: `I ran ${STEP}\nThe deploy is still open.` })
    set.model.script('#go', [calls(plan), closing.reply])
    set.session.say('sign in #go')
    await set.session.reads('⚙️ I am working Working on your request ▶ log in with password=[hidden]', { isWorking: true })
    closing.open()
    await set.session.turnEnds(1)
    const asked = await askedOfTheSmallModel(set)
    await set.session.reads('❔ I stopped. I could not tell whether I am done ▶ log in with password=[hidden]')
    assert.ok(asked.some(words => words.includes('password=[hidden]') && words.includes('The deploy is still open.')))
    assert.ok(!asked.some(words => words.includes(CANARY)))
  })

  test('a password in a question is hidden and the question stays', async t => {
    const set = await stage(t, { allow: 'TodoWrite' })
    set.model.script('#go', [calls(ask(`Is password=${CANARY} right?`)), says('Thanks.')])
    set.session.say('sign in #go')
    await set.session.reads('✋ I need you → Is password=[hidden] right?', { isWorking: true })
  })

  test('a closing question that names a password is hidden and still asks', async t => {
    const set = await stage(t)
    set.model.script('#go', [says(`Signed in.\nIs password=${CANARY} right?`)])
    await set.session.ask('sign in #go')
    await set.session.reads('✋ I need you → Is password=[hidden] right?')
  })

  test('a password held by its own tag is hidden on the row and from the small model', async t => {
    const set = await stage(t, { planTool: true, allow: 'mcp__ccd_turn__update_plan' })
    const step = `sign in with <password>${CANARY}</password> and restart`
    const closing = set.held({ say: `I ran ${step}\nThe deploy is still open.` })
    set.model.script('#go', [calls({ name: 'mcp__ccd_turn__update_plan', input: { items: [{ content: step, status: 'in_progress' }] } }), closing.reply])
    set.session.say('sign in #go')
    await set.session.reads('⚙️ I am working Working on your request ▶ sign in with <password>[hidden]</password> and restart', { isWorking: true })
    closing.open()
    await set.session.turnEnds(1)
    assert.ok(!(await askedOfTheSmallModel(set)).some(words => words.includes(CANARY)))
  })

  test('a tag that ends in a login command hides its first line and keeps the words after it', async t => {
    const set = await stage(t, { planTool: true, allow: 'mcp__ccd_turn__update_plan' })
    const step = 'use <password>fig curl -u admin:pw</password> and restart'
    const closing = set.held({ say: `Saved it.\n<password>\nplum orchard\ncurl -u admin:pw</password>\nThe deploy is still open.` })
    set.model.script('#go', [calls({ name: 'mcp__ccd_turn__update_plan', input: { items: [{ content: step, status: 'in_progress' }] } }), closing.reply])
    set.session.say('sign in #go')
    await set.session.reads('⚙️ I am working Working on your request ▶ use <password>[hidden]', { isWorking: true })
    closing.open()
    await set.session.turnEnds(1)
    const asked = await askedOfTheSmallModel(set)
    assert.ok(asked.some(words => words.includes('The deploy is still open.')))
    assert.ok(!asked.some(words => words.includes('plum orchard')))
  })

  test('a very long secret in its own tag is hidden from its first line', async t => {
    const set = await stage(t, { allow: 'TodoWrite' })
    const step = `sign in with <password>\n${'sesame opens\n'.repeat(8000)}</password>`
    set.model.script('#go', [calls(todos([step, 'in_progress']))])
    set.session.say('sign in #go')
    await set.session.reads('⚙️ I am working ▶ sign in with <password>[hidden]</password>', { isWorking: true })
  })

  test('a password that starts with a sign and a curly quote is hidden', async t => {
    const set = await stage(t, { allow: 'TodoWrite' })
    set.model.script('#go', [calls(todos(['sign in with <password>*\u2019sesame', 'in_progress']))])
    set.session.say('sign in #go')
    await set.session.reads('⚙️ I am working ▶ sign in with <password>[hidden]', { isWorking: true })
  })

  test('a description only the hider knows as secret gives way to the task type', async t => {
    const set = await stage(t, { allow: 'Bash' })
    set.model.script('#go', [calls(bash('sleep 60', `Unlock with otp ${CANARY}`, { run_in_background: true })), says('Started.'), says('Noted.')])
    await set.session.ask('sign in #go')
    await set.session.reads('⏳ Waiting on: a command')
  })

  test('a finished message that names a password is still judged done', async t => {
    const set = await stage(t, { side: request => ({ text: isJudging(request) ? FINISHED : '{}' }) })
    set.model.script('#go', [says(`I ran ${STEP}\nAll merged.`)])
    await set.session.ask('sign in #go')
    await set.session.reads('✅ Fully done. Nothing is left')
    assert.ok(!(await askedOfTheSmallModel(set)).some(words => words.includes(CANARY)))
  })

  test('a finished verdict reads could not tell when words after a secret were hidden', async t => {
    const set = await stage(t, { side: request => ({ text: isJudging(request) ? FINISHED : '{}' }) })
    set.model.script('#go', [says('Fixed the token "refresh" bug.\nThe deploy is still open.')])
    await set.session.ask('fix it #go')
    await set.session.reads('❔ I stopped. I could not tell whether I am done')
    const asked = (await askedOfTheSmallModel(set)).filter(words => words.includes(LEFT))
    assert.ok(asked.every(words => words.includes('Fixed the token [hidden]') && !words.includes('still open')))
  })

  test('the last lines of a long open secret reach neither the row nor the small model', async t => {
    const set = await stage(t, { side: request => ({ text: isJudging(request) ? FINISHED : '{}' }) })
    const block = `password: |\n${'  a line of the value\n'.repeat(900)}  ${CANARY}`
    set.model.script('#go', [says(block)])
    set.model.script('#ask', [says(`${block}?`)])
    await set.session.ask('sign in #go')
    await set.session.reads('❔ I stopped. I could not tell whether I am done')
    await set.session.ask('sign in #ask')
    await set.session.reads('✋ I need you → [hidden]')
    assert.ok(!set.model.asked.filter(isJudging).some(request => sent(request).includes(CANARY)))
  })

  test('two steps that differ only in their secret stay two rows', async t => {
    const set = await stage(t, { allow: 'TodoWrite' })
    const closing = set.held({ say: 'All merged.' })
    set.model.script('#go', [calls(todos([`Rotate password: ${CANARY}1`, 'in_progress'], [`Rotate password: ${CANARY}2`, 'pending'])), closing.reply])
    set.session.say('rotate #go')
    await set.session.reads('⚙️ I am working Rotate password ▶ Rotate password: [hidden] ○ Rotate password: [hidden]', { isWorking: true })
    closing.open()
    await set.session.turnEnds(1)
  })
})
