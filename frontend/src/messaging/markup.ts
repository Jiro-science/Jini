// Balisage restreint d'un message : **gras**, *italique*, « - » pour une liste, « > » pour une
// citation. C'est ce qui part au serveur ; la zone d'écriture, elle, montre le résultat.

// Le gras d'abord : il peut contenir de l'italique (***les deux***). Sinon, la forme large d'avant.
const BOLD = String.raw`\*\*(?=\S)(?:[^*\n]|\*[^*\n]+\*)+?(?<=\S)\*\*|\*\*(?=\S)(?:.+?)(?<=\S)\*\*`
const ITALIC = String.raw`\*(?=\S)(?:[^*]+?)(?<=\S)\*`
export const MARKS = `(${BOLD})|(${ITALIC})`

export const BULLET = /^\s*[-•]\s+/
export const QUOTE = /^>\s?/

type Run = { text: string; bold: boolean; italic: boolean }
type Kind = 'text' | 'item' | 'quote'
type Line = { kind: Kind; runs: Run[] }

function runs(text: string, bold = false, italic = false): Run[] {
  const out: Run[] = []
  let from = 0
  const plain = (to: number) => {
    if (to > from) out.push({ text: text.slice(from, to), bold, italic })
  }
  for (const match of text.matchAll(new RegExp(MARKS, 'g'))) {
    plain(match.index)
    from = match.index + match[0].length
    if (match[1]) out.push(...runs(match[1].slice(2, -2), true, italic))
    else out.push(...runs(match[0].slice(1, -1), bold, true))
  }
  plain(text.length)
  return out
}

/** Le texte sans ses marques, pour un aperçu d'une ligne (il peut être coupé). */
export function withoutMarks(text: string): string {
  return runs(text.replace(QUOTE, ''))
    .map((run) => run.text)
    .join('')
    .replaceAll('**', '')
}

function inline(run: Run): Node {
  let node: Node = document.createTextNode(run.text)
  for (const [on, tag] of [
    [run.italic, 'i'],
    [run.bold, 'b'],
  ] as const) {
    if (!on) continue
    const around = document.createElement(tag)
    around.append(node)
    node = around
  }
  return node
}

/** Montre un texte balisé dans le champ. Seuls des éléments créés ici y entrent. */
export function fill(root: HTMLElement, text: string) {
  root.replaceChildren()
  if (!text) return
  let list: HTMLElement | null = null
  for (const line of text.split('\n')) {
    const mark = [BULLET, QUOTE].find((m) => m.test(line))
    const block = document.createElement(
      mark === BULLET ? 'li' : mark === QUOTE ? 'blockquote' : 'div',
    )
    block.append(...runs(mark ? line.replace(mark, '') : line).map(inline))
    if (!block.textContent) block.append(document.createElement('br'))
    if (mark === BULLET) {
      if (!list) root.append((list = document.createElement('ul')))
      list.append(block)
    } else {
      list = null
      root.append(block)
    }
  }
}

const BLOCKS = new Set(['DIV', 'P', 'UL', 'OL', 'LI', 'BLOCKQUOTE'])

function linesOf(root: HTMLElement): Line[] {
  const lines: Line[] = []
  let current: Line | null = null
  const open = (kind: Kind) => {
    if (!current) lines.push((current = { kind, runs: [] }))
    return current
  }
  const visit = (node: Node, kind: Kind, bold: boolean, italic: boolean) => {
    if (node instanceof Text) {
      node.data.split('\n').forEach((text, n) => {
        if (n > 0) {
          open(kind)
          current = null
        }
        if (text) open(kind).runs.push({ text, bold, italic })
      })
      return
    }
    const tag = node.nodeName
    if (tag === 'BR') {
      open(kind)
      current = null
      return
    }
    const block = BLOCKS.has(tag)
    if (block) current = null
    const inside = tag === 'LI' ? 'item' : tag === 'BLOCKQUOTE' ? 'quote' : kind
    for (const child of node.childNodes)
      visit(
        child,
        inside,
        bold || tag === 'B' || tag === 'STRONG',
        italic || tag === 'I' || tag === 'EM',
      )
    if (block) current = null
  }
  for (const child of root.childNodes) visit(child, 'text', false, false)
  return lines
}

/** Une marque touche le texte : les espaces du bord restent dehors. */
function wrap(text: string, mark: string): string {
  const core = text.trim()
  if (!core) return text
  const start = text.indexOf(core)
  return text.slice(0, start) + mark + core + mark + text.slice(start + core.length)
}

function written(line: Line): string {
  const groups: { bold: boolean; parts: { italic: boolean; text: string }[] }[] = []
  for (const { text, bold, italic } of line.runs) {
    let group = groups.at(-1)
    if (!group || group.bold !== bold) groups.push((group = { bold, parts: [] }))
    const part = group.parts.at(-1)
    if (part && part.italic === italic) part.text += text
    else group.parts.push({ italic, text })
  }
  return groups
    .map(({ bold, parts }) => {
      const text = parts.map((p) => (p.italic ? wrap(p.text, '*') : p.text)).join('')
      return bold ? wrap(text, '**') : text
    })
    .join('')
}

const PREFIX: Record<Kind, string> = { text: '', item: '- ', quote: '> ' }

/** Relit le champ : le texte balisé, et rien d'autre de ce qu'il contiendrait. */
export function read(root: HTMLElement): string {
  return linesOf(root)
    .map((line) => ({ line, text: written(line) }))
    .filter(({ line, text }) => line.kind === 'text' || text.trim())
    .map(({ line, text }) => PREFIX[line.kind] + text)
    .join('\n')
}
