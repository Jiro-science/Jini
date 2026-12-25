import { useState, type PointerEvent } from 'react'

import { ample, encode, PAD, toPath, type Point } from './drawing'
import '../signing.css'

/** Dessiner sa signature au doigt, au stylet ou à la souris. */
export default function SignaturePad({ onDone }: { onDone: (drawing: string) => void }) {
  const [strokes, setStrokes] = useState<Point[][]>([])
  const [drawing, setDrawing] = useState(false)

  function point(event: PointerEvent<SVGSVGElement>): Point {
    const box = event.currentTarget.getBoundingClientRect()
    return {
      x: ((event.clientX - box.left) / box.width) * PAD.width,
      y: ((event.clientY - box.top) / box.height) * PAD.height,
    }
  }

  return (
    <div className="signature-pad">
      <svg
        viewBox={`0 0 ${PAD.width} ${PAD.height}`}
        role="img"
        aria-label="Dessinez votre signature ici"
        data-testid="signature-pad"
        onPointerDown={(event) => {
          event.currentTarget.setPointerCapture(event.pointerId)
          setDrawing(true)
          setStrokes([...strokes, [point(event)]])
        }}
        onPointerMove={(event) => {
          if (!drawing) return
          const next = point(event)
          setStrokes((all) => [...all.slice(0, -1), [...(all.at(-1) ?? []), next]])
        }}
        onPointerUp={() => setDrawing(false)}
        onPointerCancel={() => setDrawing(false)}
      >
        <path className="pad-line" d={`M60 ${PAD.height - 70}H${PAD.width - 60}`} />
        {strokes.length === 0 && (
          <text x={PAD.width / 2} y={PAD.height / 2} textAnchor="middle">
            Signez ici
          </text>
        )}
        <path className="ink" d={toPath(encode(strokes))} />
      </svg>
      <div className="actions">
        <button
          type="button"
          className="button secondary"
          disabled={strokes.length === 0}
          onClick={() => setStrokes([])}
        >
          Recommencer
        </button>
        <button
          type="button"
          className="button"
          disabled={!ample(strokes)}
          data-testid="signature-pad-done"
          onClick={() => onDone(encode(strokes))}
        >
          Utiliser cette signature
        </button>
      </div>
    </div>
  )
}
