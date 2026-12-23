import type { ReactNode } from 'react'

import type { Call } from './api'
import { BULLET, MARKS, QUOTE } from './markup'
import { CALLS } from './mentions'

// Mise en forme d'un message : gras, italique, listes, citations, liens http(s) et mentions. Le texte reste
// du texte : aucun HTML n'est interprété, React échappe tout.

const INLINE = new RegExp(
  String.raw`${MARKS}|(https?:\/\/[^\s<>"]+)|(@\{(?:[0-9a-f-]{36}|all|channel|team)\})`,
  'g',
)

function inline(text: string, nameOf: (id: string) => string, me: string): ReactNode[] {
  const out: ReactNode[] = []
  let from = 0
  for (const match of text.matchAll(INLINE)) {
    const [whole, bold, italic, link, mention] = match
    if (match.index > from) out.push(text.slice(from, match.index))
    from = match.index + whole.length
    const key = match.index
    if (bold) out.push(<strong key={key}>{inline(bold.slice(2, -2), nameOf, me)}</strong>)
    else if (italic) out.push(<em key={key}>{inline(italic.slice(1, -1), nameOf, me)}</em>)
    else if (link) {
      // La ponctuation qui suit une adresse n'en fait pas partie.
      const href = link.replace(/[.,;:!?)\]]+$/, '')
      out.push(
        <a key={key} href={href} target="_blank" rel="noopener noreferrer nofollow">
          {href}
        </a>,
        link.slice(href.length),
      )
    } else if (mention) {
      const id = mention.slice(2, -1)
      const everyone = id in CALLS
      out.push(
        <span key={key} className={everyone || id === me ? 'mention me' : 'mention'}>
          @{everyone ? CALLS[id as Call] : nameOf(id)}
        </span>,
      )
    }
  }
  if (from < text.length) out.push(text.slice(from))
  return out
}

const NUMBER = /^\s*\d{1,3}[.)]\s+/
const MARKED = [BULLET, NUMBER, QUOTE]

export function MessageText({
  body,
  nameOf,
  me,
}: {
  body: string
  nameOf: (id: string) => string
  me: string
}) {
  const blocks: ReactNode[] = []
  const lines = body.split('\n')
  for (let i = 0; i < lines.length;) {
    const start = i
    const mark = MARKED.find((m) => m.test(lines[i] ?? ''))
    const same = (line: string | undefined) =>
      line !== undefined && (mark ? mark.test(line) : !MARKED.some((m) => m.test(line)))
    while (i < lines.length && same(lines[i])) i++
    const part = lines.slice(start, i)
    if (mark === QUOTE)
      blocks.push(
        <blockquote key={start}>
          {inline(part.map((line) => line.replace(QUOTE, '')).join('\n'), nameOf, me)}
        </blockquote>,
      )
    else if (mark) {
      const items = part.map((line, n) => (
        <li key={start + n}>{inline(line.replace(mark, ''), nameOf, me)}</li>
      ))
      const first = Number.parseInt(part[0] ?? '1', 10)
      blocks.push(
        mark === BULLET ? (
          <ul key={start}>{items}</ul>
        ) : (
          <ol key={start} start={first}>
            {items}
          </ol>
        ),
      )
    } else blocks.push(<p key={start}>{inline(part.join('\n'), nameOf, me)}</p>)
  }
  return <div className="message-text">{blocks}</div>
}
