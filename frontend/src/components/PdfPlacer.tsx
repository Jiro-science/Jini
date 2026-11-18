import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import * as pdfjs from 'pdfjs-dist'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'

// Placement des champs et des signatures sur les pages du PDF (porteur, 18/11/2026 : « placer
// des champs dans un endroit précis sur le PDF »). Les pages sont dessinées dans le navigateur
// (pdf.js, sans exécuter de script du PDF). Un toucher pose l'élément choisi puis passe au
// suivant ; une zone se déplace en la faisant glisser, se redimensionne par son coin, s'ajuste
// aux flèches du clavier et se retire par ×. Coordonnées de 0 à 1, origine en haut à gauche.

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl

export type Placement = { page: number; x: number; y: number; width: number; height: number }
// `tone` : une couleur par personne (0 : l'émetteur), le nom restant toujours écrit.
export type PlaceItem = { key: string; label: string; signature: boolean; tone: number }
const TONES = ['var(--primaire)', '#2a78d6', '#eb6834', '#1f9d6b', '#7a5af8', '#c11574', '#0e9384']
const toneOf = (n: number) => TONES[n === 0 ? 0 : ((n - 1) % (TONES.length - 1)) + 1]

const MAX_PAGES = 30
const MIN_SIZE = 0.02
const round = (n: number) => Number(n.toFixed(4))
const clamp = (n: number, low: number, high: number) => Math.min(high, Math.max(low, n))

type Gesture = {
  key: string
  mode: 'move' | 'resize'
  startX: number
  startY: number
  from: Placement
  rect: DOMRect
}

export default function PdfPlacer({
  file,
  items,
  placements,
  onChange,
}: {
  file: File
  items: PlaceItem[]
  placements: Record<string, Placement>
  onChange: (key: string, placement: Placement | null) => void
}) {
  const [pages, setPages] = useState<string[]>([])
  const [failure, setFailure] = useState(false)
  const [current, setCurrent] = useState('')
  const gesture = useRef<Gesture | null>(null)

  useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const data = new Uint8Array(await file.arrayBuffer())
        const pdf = await pdfjs.getDocument({ data }).promise
        const images: string[] = []
        for (let n = 1; n <= Math.min(pdf.numPages, MAX_PAGES); n++) {
          const page = await pdf.getPage(n)
          const base = page.getViewport({ scale: 1 })
          const viewport = page.getViewport({ scale: 900 / base.width })
          const canvas = document.createElement('canvas')
          canvas.width = viewport.width
          canvas.height = viewport.height
          await page.render({ canvas, viewport }).promise
          images.push(canvas.toDataURL('image/png'))
        }
        if (!cancelled) setPages(images)
      } catch {
        if (!cancelled) setFailure(true)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [file])

  const selected = items.find((i) => i.key === current) ?? items.find((i) => !placements[i.key])
  const placedCount = items.filter((i) => placements[i.key]).length

  function place(event: PointerEvent<HTMLDivElement>, page: number) {
    if (!selected) return
    const rect = event.currentTarget.getBoundingClientRect()
    const previous = placements[selected.key]
    const width = previous?.width ?? (selected.signature ? 0.3 : 0.28)
    const height = previous?.height ?? (selected.signature ? 0.08 : 0.035)
    const x = clamp((event.clientX - rect.left) / rect.width - width / 2, 0, 1 - width)
    const y = clamp((event.clientY - rect.top) / rect.height - height / 2, 0, 1 - height)
    onChange(selected.key, { page, x: round(x), y: round(y), width, height })
    // Passe tout seul à l'élément suivant encore à placer : moins d'allers-retours.
    const next = items.find((i) => i.key !== selected.key && !placements[i.key])
    setCurrent(next?.key ?? selected.key)
  }

  function start(event: PointerEvent<HTMLElement>, key: string, mode: Gesture['mode']) {
    const from = placements[key]
    const sheet = event.currentTarget.closest('.pdf-page')
    if (!from || !sheet) return
    event.stopPropagation()
    event.currentTarget.setPointerCapture?.(event.pointerId)
    setCurrent(key)
    gesture.current = {
      key,
      mode,
      startX: event.clientX,
      startY: event.clientY,
      from,
      rect: sheet.getBoundingClientRect(),
    }
  }

  function track(event: PointerEvent<HTMLElement>) {
    const g = gesture.current
    if (!g) return
    const dx = (event.clientX - g.startX) / g.rect.width
    const dy = (event.clientY - g.startY) / g.rect.height
    const { from } = g
    if (g.mode === 'move') {
      onChange(g.key, {
        ...from,
        x: round(clamp(from.x + dx, 0, 1 - from.width)),
        y: round(clamp(from.y + dy, 0, 1 - from.height)),
      })
    } else {
      onChange(g.key, {
        ...from,
        width: round(clamp(from.width + dx, MIN_SIZE, 1 - from.x)),
        height: round(clamp(from.height + dy, MIN_SIZE, 1 - from.y)),
      })
    }
  }

  function finish(event: PointerEvent<HTMLElement>) {
    event.stopPropagation()
    gesture.current = null
  }

  function nudge(event: KeyboardEvent<HTMLDivElement>, key: string) {
    const p = placements[key]
    if (!p) return
    if (event.key === 'Delete' || event.key === 'Backspace') {
      event.preventDefault()
      onChange(key, null)
      return
    }
    const step = event.shiftKey ? 0.05 : 0.005
    const moves: Record<string, [number, number]> = {
      ArrowLeft: [-step, 0],
      ArrowRight: [step, 0],
      ArrowUp: [0, -step],
      ArrowDown: [0, step],
    }
    const move = moves[event.key]
    if (!move) return
    event.preventDefault()
    onChange(key, {
      ...p,
      x: round(clamp(p.x + move[0], 0, 1 - p.width)),
      y: round(clamp(p.y + move[1], 0, 1 - p.height)),
    })
  }

  if (failure) return <p role="alert">Aperçu impossible : ce PDF ne peut pas être affiché.</p>
  if (items.length === 0) return null
  return (
    <div className="pdf-placer" data-testid="pdf-placer">
      <label>
        Élément à placer, puis touchez la page à l’endroit voulu ({placedCount}/{items.length}{' '}
        placés)
        <select
          value={selected?.key ?? ''}
          data-testid="pdf-placer-item"
          onChange={(e) => setCurrent(e.target.value)}
        >
          {items.map((item) => (
            <option key={item.key} value={item.key}>
              {placements[item.key] ? '✓ ' : ''}
              {item.label}
            </option>
          ))}
        </select>
      </label>
      {pages.length === 0 && <p role="status">Préparation de l’aperçu…</p>}
      <div className="pdf-pages">
        {pages.map((src, page) => (
          <div
            key={page}
            className="pdf-page"
            data-testid="pdf-page"
            onPointerUp={(e) => place(e, page)}
          >
            <img src={src} alt={`Page ${page + 1}`} draggable={false} />
            {items
              .filter((i) => placements[i.key]?.page === page)
              .map((i) => {
                const p = placements[i.key]
                if (!p) return null
                return (
                  <div
                    key={i.key}
                    role="button"
                    tabIndex={0}
                    aria-label={`${i.label} : glisser pour déplacer, flèches pour ajuster`}
                    data-testid="pdf-box"
                    className={`pdf-box${i.signature ? ' signature' : ''}${
                      selected?.key === i.key ? ' active' : ''
                    }`}
                    style={{
                      ['--tone' as string]: toneOf(i.tone),
                      left: `${p.x * 100}%`,
                      top: `${p.y * 100}%`,
                      width: `${p.width * 100}%`,
                      height: `${p.height * 100}%`,
                    }}
                    onPointerDown={(e) => start(e, i.key, 'move')}
                    onPointerMove={track}
                    onPointerUp={finish}
                    onKeyDown={(e) => nudge(e, i.key)}
                  >
                    <span className="pdf-box-label">{i.label}</span>
                    <button
                      type="button"
                      className="pdf-box-remove"
                      aria-label={`Retirer ${i.label}`}
                      data-testid="pdf-box-remove"
                      onPointerDown={(e) => e.stopPropagation()}
                      onPointerUp={(e) => e.stopPropagation()}
                      onClick={(e) => {
                        e.stopPropagation()
                        onChange(i.key, null)
                        setCurrent(i.key)
                      }}
                    >
                      ×
                    </button>
                    <span
                      className="pdf-box-resize"
                      aria-hidden="true"
                      data-testid="pdf-box-resize"
                      onPointerDown={(e) => start(e, i.key, 'resize')}
                      onPointerMove={track}
                      onPointerUp={finish}
                    />
                  </div>
                )
              })}
          </div>
        ))}
      </div>
      <small>
        Glissez une zone pour la déplacer, tirez son coin pour l’agrandir. Un élément non placé va
        sur une page ajoutée à la fin du document.
      </small>
    </div>
  )
}
