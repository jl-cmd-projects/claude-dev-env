import type { Register } from 'claude-code'

import { withPointers } from './pointers'

export const register: Register = on => {
  on('prompt.attachment', { type: 'invoked_skills' }, async ($, e, next) => {
    const { scratchpadDir } = await $.session.info()
    const text = await withPointers(e.text, async (fileName, section) => {
      if (!scratchpadDir) return undefined
      const path = `${scratchpadDir}/earlier-skills/${fileName}`
      return $.fs.write(path, section).then(() => path, () => undefined)
    })
    return next({ ...e, text })
  })
}
