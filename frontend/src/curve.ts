// Tracés arrondis des graphiques : la courbe passe par chaque point sans jamais dépasser entre
// deux points (interpolation monotone de Fritsch et Carlson), donc ni creux ni pic inventé.

export type Point = [number, number]

/** Chemin SVG arrondi qui relie les points dans l'ordre. */
export function smooth(points: Point[]): string {
  const [first] = points
  if (!first) return ''
  if (points.length < 3) return `M${points.map(([x, y]) => `${x},${y}`).join(' L')}`
  const slopes = points.slice(1).map(([x, y], i) => {
    const [px = 0, py = 0] = points[i] ?? []
    return x === px ? 0 : (y - py) / (x - px)
  })
  const tangents = points.map((_, i) => {
    const before = slopes[i - 1]
    const after = slopes[i]
    if (before === undefined) return after ?? 0
    if (after === undefined) return before
    return before * after <= 0 ? 0 : (2 * before * after) / (before + after)
  })
  let path = `M${first[0]},${first[1]}`
  for (let i = 1; i < points.length; i++) {
    const [ax = 0, ay = 0] = points[i - 1] ?? []
    const [bx = 0, by = 0] = points[i] ?? []
    const third = (bx - ax) / 3
    const c1 = `${ax + third},${ay + third * (tangents[i - 1] ?? 0)}`
    const c2 = `${bx - third},${by - third * (tangents[i] ?? 0)}`
    path += ` C${c1} ${c2} ${bx},${by}`
  }
  return path
}

/** La même courbe, fermée jusqu'à la ligne de base : la surface colorée dessous. */
export function area(points: Point[], base: number): string {
  const first = points[0]
  const last = points.at(-1)
  if (!first || !last) return ''
  return `${smooth(points)} L${last[0]},${base} L${first[0]},${base} Z`
}

/** Sépare le dernier tronçon (le mois en cours, en pointillés) du reste de la courbe. */
export function split(points: Point[]): [string, string] {
  const whole = smooth(points)
  const start = points.at(-2)
  const cut = Math.max(whole.lastIndexOf(' C'), whole.lastIndexOf(' L'))
  if (!start || cut <= 0) return [whole, '']
  return [whole.slice(0, cut), `M${start[0]},${start[1]}${whole.slice(cut)}`]
}
