import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { describe, test } from 'node:test'

import { FINISHED, LEFT } from '../hooks/strip.ts'
import { PLUGIN, buttonsIn, cleanups, textIn, until } from './session.mjs'
import { agent, ask, bash, calls, says, stage, todos } from './stage.mjs'
import { hasTmux, startTerminal } from './terminal.mjs'
import { startModel } from './model.mjs'

const ROW = {
  ready: '💬 Ready for your message',
  working: '⚙️ I am working',
  needs: '✋ I need you',
  stopped: '⏹️ I stopped before finishing',
  left: '⏸️ Not done. Work is left',
  checking: '👀 Checking whether I am done',
  unknown: '❔ I stopped. I could not tell whether I am done',
  done: '✅ Fully done. Nothing is left',
}
const WORKING = { isWorking: true }
const REQUEST = 'rebuild checkout #go'
const judged = label => () => ({ text: label })

async function turn(t, replies, options = {}) {
  const set = await stage(t, { side: judged(FINISHED), ...options })
  set.model.script('#go', replies)
  await set.session.ask(REQUEST)
  return set
}

function copyOfPlugin(box) {
  const copy = path.join(box.root, 'session-strip')
  fs.cpSync(PLUGIN, copy, { recursive: true, filter: source => !/^(e2e|tests|node_modules)($|[\\/])/.test(path.relative(PLUGIN, source)) })
  return copy
}

async function reload(set, file, content) {
  const loads = () => set.session.debug().split('hooks module session-strip@inline reloaded').length
  const before = loads()
  let writtenAt = 0
  await until('the reload', () => {
    if (loads() > before) return true
    if (Date.now() - writtenAt > 3_000) {
      writtenAt = Date.now()
      fs.writeFileSync(file, content)
    }
    return false
  })
}

const OLD_STRIP = `import { atom, update } from 'claude-code'
import type { Register } from 'claude-code'

const state = atom({ plugin: 'session-strip', key: 'state' } as const, { steps: [], ask: '', isStopped: false }, { shape: 'state-1' })

export const register: Register = on => {
  on('turn.complete', async ($, e, next) => {
    await update($, state, () => ({ steps: [{ id: '1', content: 'Kept from before', status: 'pending' }], ask: 'Keep the old colors?', isStopped: false }))
    return next(e)
  })
}
`

describe('live strip', { concurrency: 8 }, () => {
  test('the terminal draws the headline above the prompt', { skip: !hasTmux() }, async t => {
    const defer = cleanups(t)
    const terminal = await startTerminal({ defer, model: await startModel(defer) })
    await terminal.shows(/^💬 Ready for your message(\s+\[-\])?$/m)
  })

  test('before any work it reads ready, and a survey hides it', async t => {
    const set = await stage(t)
    assert.equal(await set.session.row(), ROW.ready)
    assert.equal(await set.session.row({ props: { hasSurvey: true } }), '')
  })

  test('a running turn reads working', async t => {
    const set = await stage(t)
    const stop = set.held()
    set.model.script('#go', [stop.reply])
    set.session.say(REQUEST)
    await set.session.reads(ROW.working, WORKING)
    stop.open()
    await set.session.turnEnds(1)
  })

  test('a question from the agent reads I need you until it is answered', async t => {
    const set = await stage(t)
    const question = 'Which color do you want?'
    set.model.script('#go', [calls(ask(question))])
    set.session.say(REQUEST)
    await until('the question', () => set.session.permissions[0])
    await set.session.reads(`${ROW.needs} → ${question}`, WORKING)
    const [permission] = set.session.permissions
    set.session.respond(permission, { behavior: 'allow', updatedInput: { ...permission.request.input, answers: { [question]: 'Red' } } })
    await set.session.turnEnds(1)
    await set.session.reads(ROW.unknown)
  })

  test('a closing question stays through background news and clears on a reply', async t => {
    const set = await stage(t)
    const stop = set.held()
    const untilReleased = 'for i in $(seq 600); do [ -e release ] && break; sleep 0.05; done'
    set.model.script('#go', [calls(bash(untilReleased, 'Run the build', { run_in_background: true })), says('Which one should I ship?')])
    set.model.script('#reply', [stop.reply])
    await set.session.ask(REQUEST)
    fs.writeFileSync(set.file('release'), '')
    await set.session.turnEnds(2)
    assert.equal(await set.session.row(), `${ROW.needs} → Which one should I ship?`)
    set.session.say('the first one #reply')
    await set.session.reads(ROW.working, WORKING)
    stop.open()
  })

  test('an interrupted turn reads stopped', async t => {
    const set = await stage(t)
    const stop = set.held()
    set.model.script('#go', [calls(todos(['Rebuild the login', 'in_progress'])), stop.reply])
    set.session.say(REQUEST)
    await set.reaches(1)
    await set.session.interrupt()
    await set.session.reads(`${ROW.stopped} ▶ Rebuild the login`)
  })

  test('a turn that ends on an error reads stopped', async t => {
    const set = await turn(t, [{ status: 400 }])
    await set.session.reads(ROW.stopped)
  })

  test('steps left read not done even under a finished verdict', async t => {
    const set = await turn(t, [calls(todos(['Build it', 'in_progress'], ['Ship it', 'pending']))])
    await set.session.reads(`${ROW.left} ▶ Build it ○ Ship it`)
  })

  test('a closing message judged unfinished reads not done', async t => {
    const set = await turn(t, [says('The checks are still running.')], { side: judged(LEFT) })
    await set.session.reads(ROW.left)
  })

  test('a closing message judged finished reads fully done and checks off the last step', async t => {
    const set = await turn(t, [calls(todos(['Build it', 'completed'], ['Ship it', 'in_progress'])), says('Merged.')])
    await set.session.reads(`${ROW.done} ✓ Build it ✓ Ship it`)
  })

  test('a verdict the classifier cannot give reads could not tell', async t => {
    const set = await turn(t, [says('Merged.')], { side: judged('perhaps') })
    await set.session.reads(ROW.unknown)
  })

  test('the strip says it is checking until the verdict lands', async t => {
    const set = await stage(t)
    const verdict = set.gate()
    set.model.onSide(async () => (await verdict.wait, { text: FINISHED }))
    set.model.script('#go', [says('Merged.')])
    await set.session.ask(REQUEST)
    await set.session.reads(ROW.checking)
    verdict.open()
    await set.session.reads(ROW.done)
  })

  test('code saved during the check reloads and reads could not tell', async t => {
    let folder
    const set = await stage(t, { env: { CLAUDE_CODE_PLUGIN_DIR_WATCH: '1' }, pluginCopy: box => (folder = copyOfPlugin(box)) })
    const verdict = set.gate()
    set.model.onSide(async () => (await verdict.wait, { text: FINISHED }))
    set.model.script('#go', [says('Merged.')])
    await set.session.ask(REQUEST)
    await set.session.reads(ROW.checking)
    const register = path.join(folder, 'hooks', 'register.tsx')
    await reload(set, register, `${fs.readFileSync(register, 'utf8')}\n`)
    await set.session.reads(ROW.unknown)
  })

  test('steps and a question kept by an earlier copy are carried over', async t => {
    let register, current
    const set = await stage(t, {
      env: { CLAUDE_CODE_PLUGIN_DIR_WATCH: '1' },
      pluginCopy: box => {
        const folder = copyOfPlugin(box)
        register = path.join(folder, 'hooks', 'register.tsx')
        current = fs.readFileSync(register, 'utf8')
        fs.writeFileSync(register, OLD_STRIP)
        return folder
      },
    })
    set.model.script('#go', [says('Saved.')])
    await set.session.ask(REQUEST)
    await reload(set, register, current)
    await set.session.reads(`${ROW.needs} → Keep the old colors? ○ Kept from before`)
  })

  test('the todo list shows each step with its mark', async t => {
    const set = await turn(t, [calls(todos(['Read it', 'completed'], ['Build it', 'in_progress'], ['Ship it', 'pending']))])
    assert.equal(await set.session.row(WORKING), `${ROW.working} ✓ Read it ▶ Build it ○ Ship it`)
  })

  test('the task tools fill and move the list', async t => {
    const create = subject => ({ name: 'TaskCreate', input: { subject, description: subject } })
    const update = (taskId, status) => ({ name: 'TaskUpdate', input: { taskId, status } })
    const set = await turn(t, [calls(create('Build it')), calls(create('Ship it')), calls(update('1', 'completed')), calls(update('2', 'in_progress'))], { side: judged(LEFT), tasks: 'task' })
    assert.equal(await set.session.row(WORKING), `${ROW.working} ✓ Build it ▶ Ship it`)
  })

  test('the desktop plan tool fills and advances the list', async t => {
    const plan = input => calls({ name: 'mcp__ccd_turn__update_plan', input })
    const items = [{ content: 'Build it', status: 'in_progress' }, { content: 'Test it', status: 'pending' }]
    const set = await turn(t, [plan({ items }), plan({ advance: true })], { side: judged(LEFT), planTool: true, allow: 'mcp__ccd_turn__update_plan' })
    assert.equal(await set.session.row(WORKING), `${ROW.working} ✓ Build it ▶ Test it`)
  })

  test('a long list keeps the current step and counts the rest', async t => {
    const set = await turn(t, [calls(todos(...[1, 2, 3, 4, 5, 6].map(n => [`Step ${n}`, n === 4 ? 'in_progress' : 'pending'])))])
    assert.equal(await set.session.row({ ...WORKING, rows: 4 }), `${ROW.working} ▶ Step 4 ○ Step 5 +4 more`)
  })

  test("a helper's steps stay off the list", async t => {
    const set = await stage(t, { side: judged(LEFT) })
    set.model.script('#go', [calls(todos(['Build it', 'in_progress'])), calls(agent('Trace it', 'SUB1 trace', { run_in_background: false }))])
    set.model.script('SUB1', [calls(todos(['A step of the helper', 'in_progress'])), says('Traced.')])
    await set.session.ask(REQUEST)
    assert.ok(set.model.asked.some(request => /SUB1.*Todos have been modified/.test(JSON.stringify(request.messages))), 'the helper wrote its own list')
    assert.equal(await set.session.row(WORKING), `${ROW.working} ▶ Build it`)
  })

  const done = async (t, options = {}) => {
    const set = await turn(t, [says('Merged.')], { allow: 'mcp__ccd_session_mgmt__archive_session', ...options })
    await set.session.reads(options.archiveTool ? `${ROW.done} Archive` : ROW.done)
    return set
  }

  test('Archive shows when done, calls the tool and keeps the words', async t => {
    const set = await done(t, { archiveTool: 'accepts' })
    const pressed = textIn(await set.session.pressKey('archive'))
    assert.ok(pressed.startsWith(`${ROW.done} Archive`), pressed)
    await set.session.reads(`${ROW.done} Archive Archived self`)
  })

  test('a refused Archive says why', async t => {
    const set = await done(t, { archiveTool: 'refuses' })
    await set.session.pressKey('archive')
    await set.session.reads(`${ROW.done} Archive This session is pinned`)
  })

  test('there is no Archive button without the archive tool', async t => {
    const set = await done(t)
    assert.deepEqual(buttonsIn(await set.session.render()), [])
  })

  test('another strip in the same place is still drawn under this one', async t => {
    const set = await stage(t, {
      pluginCopy: box => {
        const folder = path.join(box.root, 'other-strip')
        fs.mkdirSync(path.join(folder, '.claude-plugin'), { recursive: true })
        fs.mkdirSync(path.join(folder, 'hooks'))
        fs.writeFileSync(path.join(folder, '.claude-plugin', 'plugin.json'), JSON.stringify({ name: 'other-strip', version: '1.0.0', description: 'stand-in' }))
        fs.writeFileSync(path.join(folder, 'hooks', 'hooks.json'), JSON.stringify({ modules: ['./register.tsx'] }))
        fs.writeFileSync(
          path.join(folder, 'hooks', 'register.tsx'),
          "export const register = on => on('ui.render', { component: 'AbovePrompt' }, ($, e) => {\n  const { Text } = $.ui.resolve(e)\n  return <Text>another strip</Text>\n})\n",
        )
        return [PLUGIN, folder]
      },
    })
    assert.equal(await set.session.row(), `${ROW.ready} another strip`)
  })

  test('the vscode and mobile surfaces draw the headline', async t => {
    for (const surface of ['vscode', 'mobile']) {
      const set = await stage(t, { surface })
      assert.equal(await set.session.row(), ROW.ready, surface)
    }
  })
})
