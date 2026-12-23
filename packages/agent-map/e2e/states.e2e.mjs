import assert from 'node:assert/strict'
import { describe, test } from 'node:test'

import { buttonsIn, headlineIn, labelsIn, nodesOf, sleep, textIn, until, SESSION_STRIP, AGENT_MAP } from './session.mjs'
import { agent, ask, bash, calls, edit, labels, read, says, stage, todos, write } from './stage.mjs'

const REQUEST = 'rebuild checkout for phone shoppers #go'
const WORKING = { isWorking: true }

describe('live desktop: headline and standing', { concurrency: 4 }, () => {
  test('nothing is drawn before any work, and nothing under a survey', async t => {
    const { model, session, photograph } = await stage(t)
    assert.equal(textIn(await session.render()), '')
    model.script('#go', [calls(todos(['Rebuild the login code', 'in_progress']))])
    await session.ask(REQUEST)
    assert.notEqual(textIn(await session.render()), '')
    assert.equal(textIn(await session.render({ props: { hasSurvey: true } })), '')
    await photograph('state-idle-after-work')
  })

  test('the headline follows the work and names what is worked on', async t => {
    const { model, session, held, reaches, photograph } = await stage(t, { files: { 'a.txt': 'old' } })
    const first = held()
    const second = held()
    const third = held()
    const last = held()
    model.script('#go', [
      { ...first.reply, ...calls(read('a.txt')) },
      { ...second.reply, ...calls(edit('a.txt', 'old', 'new')) },
      { ...third.reply, ...calls(bash('touch built', 'npm run build')) },
      last.reply,
    ])
    session.say(REQUEST)
    await reaches(0)
    assert.equal(headlineIn(await session.drawn(words => words !== '', WORKING)), 'Reading your request')
    first.open()
    await reaches(1)
    assert.equal(headlineIn(await session.render(WORKING)), 'Reading: rebuild checkout')
    await photograph('state-reading', WORKING)
    second.open()
    await reaches(2)
    const changing = await session.render(WORKING)
    assert.equal(headlineIn(changing), 'Changing: rebuild checkout')
    assert.match(textIn(changing), /▶ Building: rebuild checkout/)
    third.open()
    await reaches(3)
    const testing = await session.render(WORKING)
    assert.equal(headlineIn(testing), 'Testing: rebuild checkout')
    assert.match(textIn(testing), /✓ Reading\S* .*✓ Building.* ▶ Testing: rebuild checkout/)
    await photograph('state-testing', WORKING)
    last.open()
    await session.turnEnds(1)
  })

  test('the current plan step is the headline, and all steps done reads as finishing up', async t => {
    const { model, session, held, reaches } = await stage(t)
    const first = held()
    const second = held()
    model.script('#go', [
      calls(todos(['Rebuild the login code in src/login.ts', 'in_progress'], ['Publish the page', 'pending'])),
      { ...first.reply, ...calls(todos(['Rebuild the login code in src/login.ts', 'completed'], ['Publish the page', 'completed'])) },
      second.reply,
    ])
    session.say(REQUEST)
    await reaches(1)
    assert.equal(headlineIn(await session.render(WORKING)), 'Rebuilding login code')
    first.open()
    await reaches(2)
    assert.equal(headlineIn(await session.render(WORKING)), 'Finishing: rebuild checkout')
    second.open()
    await session.turnEnds(1)
  })

  test('the small model words the headline, the goal flag and the three moves', async t => {
    const moves = [{ label: 'Find slow parts', steps: [1] }, { label: 'Rebuild the pages', steps: [2] }, { label: 'Share the page', steps: [3] }]
    const { model, session, held, reaches, photograph } = await stage(t, { side: () => labels({ adds: 'A checkout that opens fast', moves, now: 'Making the pictures smaller' }) })
    const stop = held()
    model.script('#go', [calls(todos(['Measure the page', 'completed'], ['Rebuild the slow parts', 'in_progress'], ['Publish the page', 'pending'])), stop.reply])
    session.say(REQUEST)
    await reaches(1)
    const tree = await session.drawn(words => words.includes('smaller'), WORKING)
    assert.equal(headlineIn(tree), 'Making pictures smaller')
    assert.equal(textIn(tree), 'Making pictures smaller ✓ Find slow parts ▶ Rebuild pages ○ Share page ⚑ Checkout that opens fast')
    await photograph('state-model-words', WORKING)
    const routeAt = async columns => nodesOf(await session.render({ ...WORKING, columns })).find(node => node.props?.alignItems === 'flex-start').props.flexWrap
    assert.equal(await routeAt(100), 'nowrap')
    assert.equal(await routeAt(60), 'wrap')
    await photograph('state-narrow-60', { ...WORKING, columns: 60 })
    stop.open()
    await session.turnEnds(1)
  })

  test('a status sentence is never flown as the goal flag', async t => {
    const { model, session } = await stage(t, { side: () => labels({ adds: 'Still waiting on the checks' }) })
    model.script('#go', [calls(todos(['Rebuild the login code', 'in_progress']))])
    await session.ask(REQUEST)
    await sleep(3000)
    assert.doesNotMatch(textIn(await session.render(WORKING)), /⚑|Still waiting/)
  })

  test('a question from the agent reads Needs you, opens in full, and clears when answered', async t => {
    const { model, session, photograph } = await stage(t)
    const question = 'Which color do you want for the sign in button on the front page?'
    model.script('#go', [calls(ask(question))])
    session.say(REQUEST)
    await until('the question', () => session.permissions[0])
    const tree = await session.drawn(words => words.includes('Needs you'), WORKING)
    assert.equal(headlineIn(tree), 'Which color do you want for…')
    await photograph('state-needs-you', WORKING)
    const open = await session.pressKey('needs', 0, WORKING)
    assert.ok(textIn(open).includes(question))
    await photograph('state-needs-you-open', WORKING)
    const [permission] = session.permissions
    session.respond(permission, { behavior: 'allow', updatedInput: { ...permission.request.input, answers: { [question]: 'Red' } } })
    await session.turnEnds(1)
    assert.doesNotMatch(textIn(await session.render()), /Needs you/)
  })

  test('a permission prompt reads Permission needed until it is answered', async t => {
    const { model, session, photograph } = await stage(t, { allow: 'Read' })
    model.script('#go', [calls(bash('touch made', 'Make the marker'))])
    session.say(REQUEST)
    await until('the prompt', () => session.permissions[0])
    const tree = await session.drawn(words => words.includes('Permission needed'), WORKING)
    assert.match(textIn(tree), /^Needs you Permission needed/)
    await photograph('state-permission', WORKING)
    const open = await session.pressKey('needs', 0, WORKING)
    assert.ok(textIn(open).includes('Permission needed'))
    const [permission] = session.permissions
    session.respond(permission, { behavior: 'allow', updatedInput: permission.request.input })
    await session.turnEnds(1)
    assert.doesNotMatch(textIn(await session.render()), /Needs you/)
  })

  test('a turn that closes on a plain question still needs the person', async t => {
    const { model, session } = await stage(t)
    model.script('#go', [calls(todos(['Rebuild the login code', 'in_progress'])), says('I built both ways. Which one should I ship?')])
    await session.ask(REQUEST)
    const tree = await session.render()
    assert.match(textIn(tree), /^Needs you Which one should I ship\?/)
  })

  test('the same command failing twice reads Stuck, and Stuck opens the failing action', async t => {
    const { model, session, held, reaches, photograph } = await stage(t)
    const stop = held()
    const failing = bash('ls /no/such/place', 'Run the tests')
    model.script('#go', [calls(failing), calls(write('b.txt')), calls(failing), stop.reply])
    session.say(REQUEST)
    await reaches(3)
    const tree = await session.drawn(words => words.startsWith('Stuck'), WORKING)
    await photograph('state-stuck', WORKING)
    const open = await session.pressKey('stuck', 0, WORKING)
    assert.match(textIn(open), /Run the tests failed/)
    assert.ok(buttonsIn(open, 'bead:').length >= 1)
    await photograph('state-stuck-open', WORKING)
    assert.ok(tree)
    stop.open()
    await session.turnEnds(1)
  })

  test('an interrupted turn reads Stopped', async t => {
    const { model, session, held, reaches, photograph } = await stage(t)
    const stop = held()
    model.script('#go', [calls(todos(['Rebuild the login code', 'in_progress'])), stop.reply])
    session.say(REQUEST)
    await reaches(1)
    await session.interrupt()
    await session.turnEnds(1)
    const tree = await session.drawn(words => words.startsWith('Stopped'))
    assert.equal(headlineIn(tree), 'Ended early')
    await photograph('state-stopped')
  })

  test('a finished turn with plan steps left reads Paused with the count', async t => {
    const { model, session, photograph } = await stage(t)
    model.script('#go', [calls(todos(['Measure the page', 'completed'], ['Rebuild the page', 'in_progress'], ['Publish the page', 'pending']))])
    await session.ask(REQUEST)
    const tree = await session.render()
    assert.match(textIn(tree), /^Paused 2 of 3 steps left/)
    await photograph('state-paused')
  })

  test('a finished turn reads Done with the gain, else the step count, else nothing left', async t => {
    const gained = await stage(t, { side: () => labels({ adds: 'Sign in that lasts' }) })
    gained.model.script('#go', [calls(todos(['Rebuild the page', 'completed']))])
    await gained.session.ask(REQUEST)
    await gained.session.drawn(words => words.startsWith('Done Sign in that lasts'))
    await gained.photograph('state-done')

    const counted = await stage(t)
    counted.model.script('#go', [calls(todos(['Rebuild the page', 'completed'], ['Publish the page', 'completed']))])
    await counted.session.ask(REQUEST)
    assert.match(textIn(await counted.session.render()), /^Done 2 of 2 steps/)

    const bare = await stage(t)
    bare.model.script('#go', [calls(bash('touch made', 'Make the marker'))])
    await bare.session.ask(REQUEST)
    assert.match(textIn(await bare.session.render()), /^Done Nothing left to do/)
  })

  test('background helpers read Waiting until their reports arrive, one bead each', async t => {
    const { model, session, held, photograph } = await stage(t)
    const one = held()
    const two = held()
    model.script('#go', [calls(agent('Trace the triggers', 'SUB1 trace', { run_in_background: true })), calls(agent('Review the design', 'SUB2 review', { run_in_background: true })), says('Both helpers are away.')])
    model.script('SUB1', [{ ...one.reply, ...calls(bash('touch one', 'First look')) }, says('One is done.')])
    model.script('SUB2', [{ ...two.reply, ...calls(bash('touch two', 'Second look')) }, says('Two is done.')])
    session.say(REQUEST)
    await session.turnEnds(1)
    const both = await session.drawn(words => words.includes('Waiting on'))
    assert.match(textIn(both), /^Waiting on Trace the triggers, Review the design /)
    await photograph('state-waiting-helpers')
    let open = await session.pressKey('move:', 0)
    assert.deepEqual(labelsIn(open, 'bead:').filter(label => label.startsWith('⑂')), ['⑂ Helper: Trace the triggers running', '⑂ Helper: Review the design running'])
    await photograph('state-waiting-helpers-open')
    one.open()
    await session.drawn(words => words.startsWith('Waiting on Review the design '))
    two.open()
    open = await session.drawn(words => !words.includes('Waiting on'))
    assert.match(textIn(open), /^Done|^Paused/)
  })

  test('a helper run in place is one bead whose calls are counted under it', async t => {
    const { model, session, held } = await stage(t)
    const stop = held()
    model.script('#go', [calls(agent('Trace the triggers', 'SUB1 trace', { run_in_background: false })), stop.reply])
    model.script('SUB1', [calls(bash('touch one', 'First look')), calls(bash('touch two', 'Second look')), says('Traced.')])
    session.say(REQUEST)
    await until('the helper to finish', () => model.asked.some(request => (request.tools?.length ?? 0) > 1 && JSON.stringify(request.messages).includes('Traced.')))
    await session.drawn(words => words !== '', WORKING)
    const open = await session.pressKey('move:', 0, WORKING)
    assert.deepEqual(labelsIn(open, 'bead:'), ['⑂ Helper: Trace the triggers'])
    stop.open()
    await session.turnEnds(1)
  })

  test('the sibling strip hides while the map draws and returns when the agent is idle', async t => {
    const { model, session, held, reaches, photograph } = await stage(t, { plugins: [AGENT_MAP, SESSION_STRIP], side: () => ({ text: 'none' }) })
    const stop = held()
    model.script('#go', [calls(todos(['Rebuild the login code', 'in_progress'])), stop.reply])
    session.say(REQUEST)
    await reaches(1)
    assert.doesNotMatch(textIn(await session.render(WORKING)), /I am working/)
    await photograph('strip-hidden-while-working', WORKING)
    stop.open()
    await session.turnEnds(1)
    const idle = await session.render()
    assert.match(textIn(idle), /Rebuild the login code.*▶|▶ Rebuild the login code/)
    await photograph('strip-back-when-idle')
    const open = await session.pressKey('move:', 0)
    assert.ok(!textIn(open).includes('▶ Rebuild the login code'))
  })
})
