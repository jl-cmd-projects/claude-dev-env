import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import { createRequire } from 'node:module'
import path from 'node:path'

export const SHOTS = process.env.SHOTS ?? ''

const CELL = 8
const ROW = 18
const COLORS = { success: '#2fa57a', error: '#e66767', warning: '#e0a020', suggestion: '#7ab4ff', inactive: '#999999', text: '#eeeeee', promptBorder: '#3a3a3a' }
const SIZES = { title: 17, caption: 11 }
const WEIGHTS = { bold: 700, semibold: 600, regular: 400 }
const SPACES = { xs: 4, sm: 8 }

const escaped = text => String(text).replace(/[&<>"]/g, each => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[each])
const color = held => COLORS[held] ?? held
const across = held => (typeof held === 'number' ? `${held * CELL}px` : (SPACES[held] !== undefined ? `${SPACES[held]}px` : held))

function boxStyle(props) {
  const style = [`display:flex`, `flex-direction:${props.flexDirection ?? 'row'}`, `min-width:${props.minWidth ?? 0}`]
  const put = (name, held) => held !== undefined && style.push(`${name}:${held}`)
  put('gap', props.gap === undefined ? undefined : across(props.gap))
  put('column-gap', props.columnGap === undefined ? undefined : across(props.columnGap))
  put('flex-grow', props.flexGrow)
  put('flex-shrink', props.flexShrink)
  put('flex-wrap', props.flexWrap)
  put('align-items', props.alignItems)
  put('justify-content', props.justifyContent)
  put('overflow', props.overflow)
  put('width', props.width === undefined ? undefined : across(props.width))
  put('height', props.height === undefined ? undefined : `${props.height < 1 ? Math.max(3, props.height * ROW) : props.height * ROW}px`)
  put('background', props.backgroundColor === undefined ? undefined : color(props.backgroundColor))
  put('padding', props.padding === undefined ? undefined : across(props.padding))
  put('padding-inline', props.paddingX === undefined ? undefined : across(props.paddingX))
  put('padding-left', props.paddingLeft === undefined ? undefined : across(props.paddingLeft))
  return style.join(';')
}

export function htmlOf(node) {
  if (node === null || node === undefined || node === false) return ''
  if (Array.isArray(node)) return node.map(htmlOf).join('')
  if (typeof node !== 'object') return escaped(node)
  const props = node.props ?? {}
  const inside = htmlOf(node.children ?? [])
  if (node.type === 'Svg') {
    const size = `${props.width ? `width:${props.width}px;` : 'max-width:100%;'}${props.height ? `height:${props.height}px;` : ''}`
    return `<div style="${size}overflow:hidden;line-height:0;flex:none" title="${escaped(props.alt ?? '')}">${props.source}</div>`
  }
  if (node.type === 'Text') {
    const style = [
      props.color ? `color:${color(props.color)}` : '',
      props.dimColor ? 'opacity:.62' : '',
      `font-weight:${WEIGHTS[props.weight] ?? (props.bold ? 700 : 400)}`,
      props.size ? `font-size:${SIZES[props.size] ?? 13}px` : '',
      String(props.wrap ?? '').startsWith('truncate') ? 'white-space:nowrap;overflow:hidden;text-overflow:ellipsis;display:block;min-width:0' : 'white-space:pre-wrap',
    ]
    return `<span style="${style.filter(Boolean).join(';')}">${inside}</span>`
  }
  if (node.type === 'Button') {
    const plain = props.plain ? '' : `background:${props.variant === 'primary' ? '#4a6fa5' : '#333333'};border-radius:6px;padding:1px 10px;`
    return `<div role="button" style="cursor:pointer;min-width:0;${plain}${props.dimColor ? 'opacity:.62;' : ''}">${inside || escaped(props.label ?? '')}</div>`
  }
  return `<div style="${boxStyle(props)}">${inside}</div>`
}

async function playwright() {
  try {
    return await import('playwright')
  } catch {
    const root = execFileSync('npm', ['root', '-g']).toString().trim()
    return createRequire(path.join(root, 'loader.js'))('playwright')
  }
}

export async function photograph(name, body, width = 820) {
  if (!SHOTS) return null
  const { chromium } = await playwright()
  const browser = await chromium.launch()
  try {
    const page = await browser.newPage({ viewport: { width, height: 200 }, deviceScaleFactor: 2, colorScheme: 'dark' })
    await page.setContent(`<body style="margin:0;padding:14px;background:#1f1e1d;color:#eeeeee;font:13px/1.45 sans-serif">${body}</body>`)
    fs.mkdirSync(SHOTS, { recursive: true })
    const file = path.join(SHOTS, `${name}.png`)
    await page.screenshot({ path: file, fullPage: true })
    return file
  } finally {
    await browser.close()
  }
}

export const photographTree = (name, tree, columns = 100) => photograph(name, `<div style="width:${columns * CELL}px">${htmlOf(tree)}</div>`, columns * CELL + 28)

const ANSI = /\u001b\[([0-9;]*)m/g

function styleAfter(style, codes) {
  const parts = codes === '' ? [0] : codes.split(';').map(Number)
  const next = { ...style }
  for (let index = 0; index < parts.length; index += 1) {
    const code = parts[index]
    if (code === 0) Object.keys(next).forEach(key => delete next[key])
    else if (code === 1) next.bold = true
    else if (code === 2) next.dim = true
    else if (code === 7) next.inverse = true
    else if (code === 22) next.bold = next.dim = false
    else if (code === 27) next.inverse = false
    else if (code === 39) delete next.color
    else if (code === 49) delete next.ground
    else if ((code === 38 || code === 48) && parts[index + 1] === 2) {
      next[code === 38 ? 'color' : 'ground'] = `rgb(${parts.slice(index + 2, index + 5).join(',')})`
      index += 4
    } else if ((code === 38 || code === 48) && parts[index + 1] === 5) {
      next[code === 38 ? 'color' : 'ground'] = '#9a9a9a'
      index += 2
    }
  }
  return next
}

function terminalLine(line) {
  let style = {}
  return line
    .split(ANSI)
    .map((piece, index) => {
      if (index % 2) {
        style = styleAfter(style, piece)
        return ''
      }
      const ink = style.inverse ? (style.ground ?? '#1f1e1d') : (style.color ?? '#eeeeee')
      const ground = style.inverse ? (style.color ?? '#eeeeee') : (style.ground ?? 'transparent')
      return `<span style="color:${ink};background:${ground};opacity:${style.dim ? 0.6 : 1};font-weight:${style.bold ? 700 : 400}">${escaped(piece)}</span>`
    })
    .join('')
}

export const photographTerminal = (name, colored, columns) =>
  photograph(name, `<pre style="margin:0;font:13px/1.35 'DejaVu Sans Mono',monospace">${colored.split('\n').map(terminalLine).join('\n')}</pre>`, columns * CELL + 40)
