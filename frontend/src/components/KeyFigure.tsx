import type { ReactNode } from 'react'

import { smooth, type Point } from '../curve'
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
  onOpen,
  open = false,
}: {
  icon: IconName
  tone: Tone
  label: string
  value: string
  note?: ReactNode
  trend?: number[]
  testId?: string
  // La carte mène à ce qu'elle compte ; `open` : c'est ce qui est affiché en ce moment.
  onOpen?: () => void
  open?: boolean
}) {
  const className = `key-figure ${tone}${trend ? ' with-trend' : ''}`
  const content = (
    <>
      <span className={`tile ${tone}`}>
        <Icon name={icon} />
      </span>
      <span className="key-text">
        <span className="key-label">{label}</span>
        <strong>{value}</strong>
        {note && <span className="key-note">{note}</span>}
      </span>
      {trend && trend.length > 1 && <Trend values={trend} />}
    </>
  )
  if (!onOpen)
    return (
      <div className={className} data-testid={testId}>
        {content}
      </div>
    )
  return (
    <button
      type="button"
      className={className}
      data-testid={testId}
      aria-pressed={open}
      onClick={onOpen}
    >
      {content}
      <Icon name="chevron" />
    </button>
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
      <path d={smooth(points.map((p): Point => [p.x, p.y]))} />
      {/* Trait de longueur nulle à bout rond : un point qui reste rond quand la courbe s'étire. */}
      {last && <line x1={last.x} y1={last.y} x2={last.x} y2={last.y} />}
    </svg>
  )
}
