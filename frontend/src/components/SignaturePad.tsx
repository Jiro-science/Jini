import { useRef, useState, type PointerEvent } from 'react'

// Signature dessinée (SPEC §6.H, visuelle seulement) : au doigt sur téléphone, à la souris sur
// ordinateur. Les tracés sont gardés en coordonnées normalisées (0 à 1) et redessinés en vecteurs
// sur le document scellé. Facultative : la preuve reste l'identification et le consentement.

export type Strokes = number[][][]

const WIDTH = 320
const HEIGHT = 130

export default function SignaturePad({ onChange }: { onChange: (strokes: Strokes) => void }) {
  const canvas = useRef<HTMLCanvasElement | null>(null)
  const [strokes, setStrokes] = useState<Strokes>([])
  const drawing = useRef(false)

  function point(event: PointerEvent<HTMLCanvasElement>): [number, number] {
    const rect = event.currentTarget.getBoundingClientRect()
    const x = Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width))
    const y = Math.min(1, Math.max(0, (event.clientY - rect.top) / rect.height))
    return [Number(x.toFixed(4)), Number(y.toFixed(4))]
  }

  function paint(all: Strokes) {
    const ctx = canvas.current?.getContext('2d')
    if (!ctx) return
    ctx.clearRect(0, 0, WIDTH, HEIGHT)
    ctx.lineWidth = 2
    ctx.lineCap = 'round'
    ctx.lineJoin = 'round'
    ctx.strokeStyle = '#101828'
    for (const stroke of all) {
      ctx.beginPath()
      stroke.forEach(([x, y], i) => {
        const px = (x ?? 0) * WIDTH
        const py = (y ?? 0) * HEIGHT
        if (i === 0) ctx.moveTo(px, py)
        else ctx.lineTo(px, py)
      })
      ctx.stroke()
    }
  }

  function start(event: PointerEvent<HTMLCanvasElement>) {
    drawing.current = true
    event.currentTarget.setPointerCapture(event.pointerId)
    const next = [...strokes, [point(event)]]
    setStrokes(next)
    paint(next)
  }

  function move(event: PointerEvent<HTMLCanvasElement>) {
    if (!drawing.current) return
    const next = strokes.map((s, i) => (i === strokes.length - 1 ? [...s, point(event)] : s))
    setStrokes(next)
    paint(next)
  }

  function end() {
    if (!drawing.current) return
    drawing.current = false
    onChange(strokes)
  }

  function clear() {
    setStrokes([])
    paint([])
    onChange([])
  }

  return (
    <div className="signature-pad">
      <span>Signature dessinée (facultative)</span>
      <canvas
        ref={canvas}
        width={WIDTH}
        height={HEIGHT}
        data-testid="signature-pad"
        aria-label="Zone de signature"
        onPointerDown={start}
        onPointerMove={move}
        onPointerUp={end}
        onPointerLeave={end}
      />
      <button type="button" className="button secondary" onClick={clear}>
        Effacer
      </button>
    </div>
  )
}
