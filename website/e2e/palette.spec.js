/**
 * The page's colours: the corpus's palette, in one stylesheet.
 *
 * Read from the files, in Node: no browser, no server.
 */

const fs = require('fs')
const path = require('path')
const { test, expect } = require('@playwright/test')

const SRC = path.join(__dirname, '..', 'src')
const PALETTE = path.join(__dirname, '..', '..', 'governance', 'qm', 'ci', 'palette.py')

/** Golden Layout's own sheet, the icon font's, and the JSON viewer's. */
const NOT_OURS = new Set(['golden-layout.css', 'material-icons.css', 'json.css'])

const bare = text => text.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|\s)\/\/.*$/gm, '$1')

function sheets(dir = SRC) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap(entry => {
    const at = path.join(dir, entry.name)
    if (entry.isDirectory()) return sheets(at)
    return /\.s?css$/.test(entry.name) && !NOT_OURS.has(entry.name) ? [at] : []
  })
}

const theme = bare(fs.readFileSync(path.join(SRC, 'theme.css'), 'utf8'))

function declared(selector) {
  const from = theme.indexOf(`${selector} {`)
  const block = theme.slice(from, theme.indexOf('}', from))
  return Object.fromEntries([...block.matchAll(/(--[\w-]+):\s*([^;]+);/g)].map(m => [m[1], m[2]]))
}

test.describe('the palette', () => {
  test('both schemes are the corpus palette', () => {
    test.skip(!fs.existsSync(PALETTE), 'governance/qm is not checked out')
    // A palette row reads `"ground": ("#light", "#dark"),`.
    const rows = Object.fromEntries(
      [...fs.readFileSync(PALETTE, 'utf8').matchAll(/^\s+"([\w-]+)": \("(#\w{6})", "(#\w{6})"\)/gm)].map(
        m => [m[1], { light: m[2], dark: m[3] }]
      )
    )
    const names = { link: 'core' }
    // Mutation: give either scheme a ground of its own -- this fails.
    for (const [scheme, selector] of [
      ['dark', ':root'],
      ['light', ":root[data-theme='light']"],
    ]) {
      const said = declared(selector)
      for (const token of ['ground', 'surface', 'sunken', 'ink', 'muted', 'line', 'accent', 'ok', 'warn', 'warn-bg', 'link']) {
        expect(said[`--${token}`], `${scheme} ${token}`).toBe(rows[names[token] || token][scheme])
      }
    }
  })

  test('every other stylesheet names a token, never a colour', () => {
    // Mutation: write any rule's colour as #999 -- this names its file.
    const found = sheets()
      .filter(at => path.basename(at) !== 'theme.css')
      .flatMap(at =>
        (bare(fs.readFileSync(at, 'utf8')).match(/:[^;{}]*(#[0-9a-fA-F]{3,8}\b|rgba?\()[^;{}]*;/g) || []).map(
          rule => `${path.relative(SRC, at)}${rule}`
        )
      )
    expect(found).toEqual([])
  })

  test('every token a stylesheet names is declared', () => {
    // Mutation: drop --line from theme.css -- every rule that draws with it is named.
    const known = new Set([...theme.matchAll(/(--[\w-]+):/g)].map(m => m[1]))
    // Set by the page on the element that uses it (Scale.js).
    known.add('--at')
    const missing = sheets().flatMap(at =>
      [...bare(fs.readFileSync(at, 'utf8')).matchAll(/var\((--[\w-]+)/g)]
        .filter(m => !known.has(m[1]))
        .map(m => `${path.relative(SRC, at)}: ${m[1]}`)
    )
    expect(missing).toEqual([])
  })
})
