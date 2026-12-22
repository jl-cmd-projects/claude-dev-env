import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'

import type { SavedSkill } from '../types'
import { fileNameFor, pointersTo, sectionsIn } from './pointers'

const saved = atom({ plugin: 'lean-compaction', key: 'saved' } as const, [] as readonly SavedSkill[])

/**
 * Saves each skill the engine resends after a compaction, and sends its file name in place of its text.
 *
 * The engine drops the skills it resent once a session is resumed, so the list is kept with the
 * conversation and rides on the skill listing whenever a compaction resends no skill itself.
 */
export const register: Register = on => {
  let isListed = false

  on('prompt.attachment', { type: 'invoked_skills' }, async ($, e, next) => {
    if (e.agentId) return next(e)
    isListed = true
    const folder = (await $.session.info()).scratchpadDir?.replaceAll('\\', '/')
    const added: SavedSkill[] = []
    const whole: string[] = []
    for (const { name, text } of sectionsIn(e.text)) {
      const file = `${folder}/earlier-skills/${fileNameFor(name)}`
      const isSaved = folder !== undefined && (await $.fs.write(file, text).then(() => true, () => false))
      if (isSaved) added.push({ name, file })
      else whole.push(text)
    }
    const names = new Set(added.map(({ name }) => name))
    const all = await update($, saved, earlier => [...earlier.filter(({ name }) => !names.has(name)), ...added], { lasts: 'transcript' })
    if (all.length === 0) return next(e)
    return next({ ...e, text: [pointersTo(all), ...whole].join('\n\n---\n\n') })
  })

  on('prompt.attachment', { type: 'skill_listing' }, async ($, e, next) => {
    const wasListed = isListed
    if (!e.agentId) isListed = false
    if (e.agentId || wasListed) return next(e)
    const earlier = await read($, saved)
    return earlier.length === 0 ? next(e) : next({ ...e, text: `${e.text}\n\n${pointersTo(earlier)}` })
  })
}
