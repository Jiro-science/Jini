// Typographie française des textes affichés : une espace insécable avant « ? », « ! », « : » et
// « ; », pour qu'ils ne passent jamais seuls à la ligne (demande du porteur, 24 décembre 2026).
// Lancé par `npm run lint` ; `node typography.mjs --fix` corrige.
import { readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { parseSync } from 'vite'

const NBSP = '\u00a0'
const BREAKABLE = /(?<=\S) (?=[?!:;](?:[\s»)…]|$))/g
// Le signe suit une valeur : `${nom} : …` ou `<strong>{nom}</strong> : …`.
const AFTER_VALUE = /^ (?=[?!:;](?:[\s»)…]|$))/
const TEXTS = { Literal: 'raw', TemplateElement: 'value', JSXText: 'raw' }
const fix = process.argv.includes('--fix')

function files(folder) {
  return readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
    const path = join(folder, entry.name)
    if (entry.isDirectory()) return files(path)
    return /\.tsx?$/.test(entry.name) ? [path] : []
  })
}

function* texts(node) {
  if (Array.isArray(node)) for (const child of node) yield* texts(child)
  else if (node && typeof node === 'object') {
    const text = node.type === 'Literal' ? typeof node.value === 'string' : node.type in TEXTS
    if (text) yield node
    else for (const child of Object.values(node)) yield* texts(child)
  }
}

let found = 0
for (const path of files('src')) {
  let source = readFileSync(path, 'utf8')
  const { program, errors } = parseSync(path, source)
  if (errors.length > 0) throw new Error(`${path} : ${errors[0].message}`)
  // De la fin au début : remplacer un signe ne déplace pas les textes d'avant.
  for (const { start, end, type } of [...texts(program)].sort((a, b) => b.start - a.start)) {
    const text = source.slice(start, end)
    const right = (type === 'Literal' ? text : text.replace(AFTER_VALUE, NBSP)).replace(
      BREAKABLE,
      NBSP,
    )
    if (right === text) continue
    found += 1
    if (fix) source = source.slice(0, start) + right + source.slice(end)
    else console.error(`${path}:${source.slice(0, start).split('\n').length}: ${text.trim()}`)
  }
  if (fix) writeFileSync(path, source)
}
if (found > 0) {
  console.error(
    `${found} texte(s) sans espace insécable${fix ? ' : corrigés.' : '. Corriger : node typography.mjs --fix'}`,
  )
  if (!fix) process.exit(1)
}
