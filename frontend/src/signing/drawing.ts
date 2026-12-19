import type { FieldPlace } from '../api'

// Signature dessinée : des traits « x,y x,y;x,y … » en entiers sur un cadre de 1000 par 400, le
// format vérifié par le serveur (policies/signatures.py). Jamais une image.
export const PAD = { width: 1000, height: 400 }
const MAX = 7500

export type Point = { x: number; y: number }

export function encode(strokes: Point[][]): string {
  const all = strokes.filter((stroke) => stroke.length > 0)
  const write = (step: number) =>
    all
      .map((stroke) =>
        stroke
          .filter((_, i) => i % step === 0 || i === stroke.length - 1)
          .map((p) => `${clamp(p.x, PAD.width)},${clamp(p.y, PAD.height)}`)
          .join(' '),
      )
      .join(';')
  // Un long geste garde un point sur deux, sur trois… jusqu'à tenir dans la limite.
  let step = 1
  while (write(step).length > MAX && step < 50) step += 1
  return write(step)
}

function clamp(value: number, max: number): number {
  return Math.round(Math.min(max, Math.max(0, value)))
}

/** Tracé SVG d'une signature enregistrée. */
export function toPath(drawing: string): string {
  return drawing
    .split(';')
    .filter(Boolean)
    .map((stroke) => `M${stroke.split(' ').join('L')}`)
    .join('')
}

/** Assez ample pour être une signature (même seuil que le serveur). */
export function ample(strokes: Point[][]): boolean {
  const points = strokes.flat()
  if (points.length < 4) return false
  const xs = points.map((p) => p.x)
  const ys = points.map((p) => p.y)
  const spread = (v: number[]) => Math.max(...v) - Math.min(...v)
  return Math.max(spread(xs), spread(ys)) >= 60
}

/** Position d'un champ sur sa page, en pourcentages. */
export function spotStyle(place: FieldPlace) {
  return {
    left: `${place.x * 100}%`,
    top: `${place.y * 100}%`,
    width: `${place.width * 100}%`,
    height: `${place.height * 100}%`,
  }
}
