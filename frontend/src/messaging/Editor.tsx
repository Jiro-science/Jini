import {
  useEffect,
  useImperativeHandle,
  useLayoutEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type Ref,
} from 'react'

import Icon from '../components/Icon'
import { fill, read } from './markup'

// Champ de saisie qui montre la mise en forme. Le navigateur tient le texte, le curseur et
// l'annulation (Ctrl+Z) ; il n'y entre que du texte brut, et `read` n'en ressort que le balisage
// d'un message. `execCommand` est ancien mais reste la seule voie qui garde l'annulation.

const run = (command: string, value?: string) => document.execCommand(command, false, value)

/** Mises en forme du navigateur (clavier, menu du téléphone) hors de notre balisage. */
const KEPT_FORMATS = new Set(['formatBold', 'formatItalic'])
const REFUSED = new Set(['insertLink', 'insertHorizontalRule', 'insertOrderedList'])
const FOREIGN = new Set(['insertFromPaste', 'insertFromDrop', 'insertFromYank'])

type Format = 'bold' | 'italic' | 'list' | 'quote'
const FORMATS: { key: Format; label: string; hint: string }[] = [
  { key: 'bold', label: 'Gras', hint: 'Gras (Ctrl+B)' },
  { key: 'italic', label: 'Italique', hint: 'Italique (Ctrl+I)' },
  { key: 'list', label: 'Liste', hint: 'Liste à puces' },
  { key: 'quote', label: 'Citation', hint: 'Citation, en retrait' },
]

export type EditorHandle = {
  focus: () => void
  clear: () => void
  /** Remet un texte avant ce qui a été écrit depuis (envoi raté). */
  restore: (text: string) => void
  /** Écrit au curseur ; `over` : à la place des derniers caractères. */
  write: (text: string, over?: number) => void
}

export default function Editor({
  ref,
  initial,
  label,
  placeholder,
  formatting,
  suggestions,
  active,
  testId,
  onChange,
  onCaret,
  onKeyDown,
  onFiles,
}: {
  ref?: Ref<EditorHandle>
  initial: string
  label: string
  placeholder?: string
  /** Montre la barre Gras, Italique, Liste, Citation. */
  formatting: boolean
  /** Liste de propositions ouverte, et celle qui est choisie. */
  suggestions?: string
  active?: string
  testId?: string
  onChange: (text: string) => void
  /** Texte juste avant le curseur ; `null` : rien à compléter. */
  onCaret?: (before: string | null) => void
  onKeyDown?: (event: KeyboardEvent) => void
  /** Fichiers collés ou déposés. */
  onFiles?: (files: File[]) => void
}) {
  const field = useRef<HTMLDivElement>(null)
  const place = useRef<Range | null>(null)
  const [empty, setEmpty] = useState(!initial)
  const [on, setOn] = useState<Record<Format, boolean>>({
    bold: false,
    italic: false,
    list: false,
    quote: false,
  })
  const events = useRef({ onChange, onCaret, onFiles })
  useEffect(() => {
    events.current = { onChange, onCaret, onFiles }
  })

  function around(tag: 'ul' | 'blockquote'): boolean {
    const node = getSelection()?.anchorNode
    const element = node instanceof Element ? node : node?.parentElement
    const found = element?.closest(tag)
    return !!found && !!field.current?.contains(found)
  }

  /** Reprend le curseur là où il était : un bouton choisi au clavier l'avait quitté. */
  function focus() {
    const root = field.current
    if (!root || document.activeElement === root) return
    const selection = getSelection()
    // Souvent encore là ; `place` date du dernier changement annoncé, parfois avec du retard.
    const at =
      selection?.rangeCount && root.contains(selection.anchorNode)
        ? selection.getRangeAt(0).cloneRange()
        : place.current
    root.focus()
    if (!selection) return
    if (at && root.contains(at.startContainer)) {
      selection.removeAllRanges()
      selection.addRange(at)
    } else {
      selection.selectAllChildren(root)
      selection.collapseToEnd()
    }
  }

  /** Le curseur est sur une ligne vide. Firefox garde les lignes d'une citation dans un seul bloc,
   * séparées par des <br>. */
  function onEmptyLine(): boolean {
    const { anchorNode: at, anchorOffset: offset } = getSelection() ?? {}
    if (!(at instanceof Element)) return at?.textContent === ''
    if (!at.textContent) return true
    const around = [at.childNodes[(offset ?? 0) - 1], at.childNodes[offset ?? 0]]
    return around.every((node) => !node || node.nodeName === 'BR')
  }

  function leaveQuote() {
    run('formatBlock', 'div')
    // Firefox garde la citation autour de la ligne : on la retire comme un retrait.
    if (around('blockquote')) run('outdent')
  }

  function apply(format: Format) {
    focus()
    if (format === 'bold' || format === 'italic') run(format)
    else if (format === 'list') {
      if (around('blockquote')) leaveQuote()
      run('insertUnorderedList')
    } else if (around('blockquote')) leaveQuote()
    else {
      if (around('ul')) run('insertUnorderedList')
      run('formatBlock', 'blockquote')
    }
    look()
  }

  /** Relit le curseur : boutons enfoncés, texte à compléter. */
  function look() {
    const root = field.current
    const selection = getSelection()
    if (!root || !selection?.rangeCount || !root.contains(selection.anchorNode)) return
    place.current = selection.getRangeAt(0).cloneRange()
    const next = {
      bold: document.queryCommandState('bold'),
      italic: document.queryCommandState('italic'),
      list: around('ul'),
      quote: around('blockquote'),
    }
    setOn((before) => (FORMATS.every(({ key }) => before[key] === next[key]) ? before : next))
    const { anchorNode, anchorOffset, isCollapsed } = selection
    events.current.onCaret?.(
      !isCollapsed
        ? null
        : anchorNode instanceof Text
          ? anchorNode.data.slice(0, anchorOffset)
          : '',
    )
  }

  function changed() {
    const root = field.current
    if (!root) return
    // En joignant deux lignes, le navigateur recopie parfois leur style : on ne garde que le texte.
    for (const styled of root.querySelectorAll('[style]')) styled.removeAttribute('style')
    setEmpty(!root.textContent && !root.querySelector('ul, blockquote, div + div'))
    events.current.onChange(read(root))
    look()
  }

  useImperativeHandle(ref, () => ({
    focus,
    clear() {
      field.current?.replaceChildren()
      place.current = null
      setEmpty(true)
      events.current.onChange('')
    },
    restore(text) {
      const root = field.current
      if (!root) return
      const since = read(root)
      fill(root, since.trim() ? `${text}\n${since}` : text)
      place.current = null
      if (document.activeElement === root) {
        getSelection()?.selectAllChildren(root)
        getSelection()?.collapseToEnd()
      }
      changed()
    },
    write(text, over = 0) {
      focus()
      const selection = getSelection()
      if (over > 0 && selection?.anchorNode instanceof Text) {
        const { anchorNode: node, anchorOffset: at } = selection
        selection.setBaseAndExtent(node, at - over, node, at)
      }
      run('insertText', text)
    },
  }))

  // Le contenu de départ, une fois : ensuite React ne touche plus au champ.
  const [start] = useState(initial)
  useLayoutEffect(() => {
    if (field.current) fill(field.current, start)
  }, [start])

  const lookNow = useRef(look)
  useEffect(() => {
    lookNow.current = look
  })
  useEffect(() => {
    const root = field.current
    if (!root) return
    const moved = () => lookNow.current()
    const take = (data: DataTransfer | null) => {
      const files = [...(data?.files ?? [])]
      if (files.length > 0) events.current.onFiles?.(files)
      else {
        const text = data?.getData('text/plain').replace(/\r\n?/g, '\n')
        if (!text) return
        // Reposer le curseur ferme la frappe en cours : Ctrl+Z n'annule que le collage.
        const selection = getSelection()
        const at = selection?.rangeCount ? selection.getRangeAt(0).cloneRange() : null
        if (selection && at) {
          selection.removeAllRanges()
          selection.addRange(at)
        }
        run('insertText', text)
      }
    }
    // Coller ou déposer : le texte brut seulement, jamais le HTML d'une autre page.
    const paste = (event: ClipboardEvent) => {
      event.preventDefault()
      take(event.clipboardData)
    }
    const drop = (event: DragEvent) => {
      event.preventDefault()
      take(event.dataTransfer)
    }
    const still = (event: Event) => event.preventDefault()
    const before = (event: InputEvent) => {
      const kind = event.inputType
      if (FOREIGN.has(kind)) {
        event.preventDefault()
        take(event.dataTransfer)
      } else if (REFUSED.has(kind) || (kind.startsWith('format') && !KEPT_FORMATS.has(kind)))
        event.preventDefault()
    }
    document.addEventListener('selectionchange', moved)
    root.addEventListener('paste', paste)
    root.addEventListener('drop', drop)
    root.addEventListener('dragstart', still)
    root.addEventListener('beforeinput', before)
    return () => {
      document.removeEventListener('selectionchange', moved)
      root.removeEventListener('paste', paste)
      root.removeEventListener('drop', drop)
      root.removeEventListener('dragstart', still)
      root.removeEventListener('beforeinput', before)
    }
  }, [])

  return (
    <>
      {formatting && (
        <div className="format-bar" role="toolbar" aria-label="Mise en forme">
          {FORMATS.map(({ key, label: name, hint }) => (
            <button
              key={key}
              type="button"
              title={hint}
              aria-pressed={on[key]}
              // Le curseur et la sélection restent dans le texte.
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => apply(key)}
              data-testid={`format-${key}`}
            >
              {key === 'bold' && <b aria-hidden>B</b>}
              {key === 'italic' && <i aria-hidden>I</i>}
              {key === 'list' && <Icon name="list" />}
              {key === 'quote' && <Icon name="quote" />}
              {name}
            </button>
          ))}
        </div>
      )}
      <div
        ref={field}
        className="editor message-text"
        contentEditable
        suppressContentEditableWarning
        role="textbox"
        aria-multiline
        aria-label={label}
        aria-placeholder={placeholder}
        aria-autocomplete={onCaret ? 'list' : undefined}
        aria-controls={suggestions}
        aria-activedescendant={active}
        data-placeholder={placeholder}
        data-empty={empty}
        spellCheck
        onFocus={() => {
          run('styleWithCSS', 'false')
          run('defaultParagraphSeparator', 'div')
        }}
        onBlur={look}
        onInput={changed}
        onKeyDown={(event) => {
          onKeyDown?.(event)
          if (event.defaultPrevented || event.nativeEvent.isComposing) return
          // Firefox ne fait pas toujours ces raccourcis lui-même.
          const shortcut = { b: 'bold', i: 'italic' }[event.key.toLowerCase()]
          if (shortcut && (event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey) {
            event.preventDefault()
            run(shortcut)
            look()
            return
          }
          if (event.key !== 'Enter') return
          event.preventDefault()
          // Une ligne vide termine la citation ; le navigateur le fait déjà pour une liste.
          if (around('blockquote') && onEmptyLine()) leaveQuote()
          else run('insertParagraph')
        }}
        data-testid={testId}
      />
    </>
  )
}
