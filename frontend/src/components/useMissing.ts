import { useEffect, useState, type RefObject } from 'react'

type Field = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement

const written = (element: Element | null | undefined) =>
  [...(element?.childNodes ?? [])]
    .filter((node) => node.nodeType === Node.TEXT_NODE)
    .map((node) => node.textContent)
    .join(' ')
    .trim()

/** Le nom d'un champ, tel qu'il est écrit à l'écran. */
function nameOf(field: Field): string {
  const file = field.closest('.file-drop')?.getAttribute('aria-label')
  if (file) return file
  if (field.type === 'radio') {
    const legend = field.closest('fieldset')?.querySelector('legend')?.textContent?.trim()
    if (legend) return legend.replace(/\s*\?$/, '')
  }
  const name = written(field.labels?.[0]) || field.getAttribute('aria-label') || ''
  return name.replace(/\s*[?:]$/, '')
}

/**
 * Ce qui empêche d'envoyer un formulaire, dit en toutes lettres à côté du bouton : le petit
 * message du navigateur passe inaperçu, et ne se voit pas du tout sur une étape repliée.
 */
export function useMissing(place: RefObject<HTMLElement | null>) {
  const [text, setText] = useState<string | null>(null)
  useEffect(() => {
    const form = place.current?.closest('form')
    if (!form) return
    let empty = new Set<string>()
    let wrong = new Set<string>()
    const collect = (event: Event) => {
      const field = event.target as Field
      if (empty.size + wrong.size === 0)
        // Un événement par champ, l'un après l'autre : une seule phrase, une fois le dernier passé.
        setTimeout(() => {
          const kinds = [
            empty.size > 0 && `Il manque : ${[...empty].join(', ')}.`,
            wrong.size > 0 && `À corriger : ${[...wrong].join(', ')}.`,
          ]
          setText(kinds.filter(Boolean).join(' '))
          empty = new Set()
          wrong = new Set()
        })
      const { valueMissing, customError } = field.validity
      ;(valueMissing || customError ? empty : wrong).add(nameOf(field) || 'un champ')
    }
    const clear = () => setText(null)
    form.addEventListener('invalid', collect, true)
    form.addEventListener('input', clear)
    return () => {
      form.removeEventListener('invalid', collect, true)
      form.removeEventListener('input', clear)
    }
  }, [place])
  return [text, setText] as const
}
