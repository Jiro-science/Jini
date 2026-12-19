import type { ReactNode } from 'react'

import Icon, { type IconName } from './Icon'

type Tone = 'ok' | 'info' | 'attente' | 'ko'

/** Chiffre clé : ce que c'est, combien, et un repère. `trend` : les derniers mois, en courbe. */
export default function KeyFigure({
  icon,
  tone,
  label,
  value,
  note,
  trend,
  testId,
}: {
  icon: IconName
  tone: Tone
  label: string
  value: string
  note?: ReactNode
  trend?: number[]
  testId?: string
}) {
  return (
    <div className={`key-figure ${tone}${trend ? ' with-trend' : ''}`} data-testid={testId}>
      <span className={`tile ${tone}`}>
        <Icon name={icon} />
      </span>
      <div>
        <span className="key-label">{label}</span>
        <strong>{value}</strong>
        {note && <span className="key-note">{note}</span>}
      </div>
      {trend && trend.length > 1 && <Trend values={trend} />}
    </div>
  )
}

// Courbe sans axe : elle ne donne que l'allure, le dernier mois est marqué d'un point. Les
// valeurs exactes sont dans le graphique et le rapport mensuel.
function Trend({ values }: { values: number[] }) {
  const max = Math.max(...values, 1)
  const points = values.map((value, i) => ({
    x: 2 + (i * 196) / (values.length - 1),
    y: 22 - (value / max) * 18,
  }))
  const last = points.at(-1)
  return (
    <svg className="trend" viewBox="0 0 200 26" preserveAspectRatio="none" aria-hidden="true">
      <polyline points={points.map((p) => `${p.x},${p.y}`).join(' ')} />
      {/* Trait de longueur nulle à bout rond : un point qui reste rond quand la courbe s'étire. */}
      {last && <line x1={last.x} y1={last.y} x2={last.x} y2={last.y} />}
    </svg>
  )
}
