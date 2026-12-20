import { useState } from 'react'

import type { CapitalView } from '../api'
import { formatXaf } from '../format'
import { personColor } from '../people-colors'
import Bars from './Bars'
import Donut from './Donut'
import { useWidth } from './useWidth'

// Graphiques du capital (SPEC §6.B) : répartition, ce qui est versé, évolution dans le temps.
// Sans dépendance. Chaque valeur est écrite ; la liste des associés reste affichée en dessous.

const FORMAT = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })
// La fine insécable (U+202F) manque à la police de Jini : espace insécable ordinaire.
const count = (value: number) => FORMAT.format(value).replaceAll('\u202f', '\u00a0')
const DAY = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium' })

export default function CapitalCharts({ view }: { view: CapitalView }) {
  const holders = view.positions.filter((p) => p.shares > 0)
  const amounts = view.positions.filter((p) => Number(p.subscribed_xaf ?? 0) > 0)
  return (
    <section className="charts" data-testid="capital-charts">
      {holders.length > 0 && (
        <figure>
          <figcaption>Qui détient le capital</figcaption>
          <Bars
            testId="chart-distribution"
            rows={holders.map((p) => ({
              key: p.shareholder_id,
              label: p.name,
              value: `${p.percent.replace('.', ',')} %`,
              part: Number(p.percent) / 100,
              color: personColor(p.rank),
            }))}
          />
        </figure>
      )}
      {amounts.length > 0 && <Paid positions={amounts} />}
      {view.history.length > 0 && <Evolution history={view.history} />}
      {holders.length > 0 && (
        <figure>
          <figcaption>La répartition du capital</figcaption>
          <Donut
            testId="chart-donut"
            center={count(view.total_shares)}
            caption="actions"
            slices={holders.map((p) => ({
              key: p.shareholder_id,
              label: p.name,
              value: `${p.percent.replace('.', ',')} %`,
              part: Number(p.percent) / 100,
              color: personColor(p.rank),
            }))}
          />
        </figure>
      )}
    </section>
  )
}

// Chacun s'est engagé sur un montant, puis le verse. Une phrase par personne, et une barre : le
// vert est versé, le jaune reste à verser.
function Paid({ positions }: { positions: CapitalView['positions'] }) {
  return (
    <figure>
      <figcaption>Chacun a-t-il versé ce qu'il a promis ?</figcaption>
      <ul className="paid" data-testid="chart-paid">
        {positions.map((p) => {
          const promised = Number(p.subscribed_xaf)
          const paid = Math.min(Number(p.paid_xaf ?? 0), promised)
          const left = promised - paid
          return (
            <li key={p.shareholder_id}>
              <span>{p.name}</span>
              <span className={`pill ${left > 0 ? 'attente' : 'ok'}`}>
                {left > 0 ? `Reste ${formatXaf(left)}` : 'Tout est versé'}
              </span>
              <i className="paid-bar" aria-hidden="true">
                <b className="done" style={{ flexGrow: paid }} />
                <b className="left" style={{ flexGrow: left }} />
              </i>
              <small>
                {left > 0
                  ? `${formatXaf(paid)} versés sur les ${formatXaf(promised)} promis`
                  : `${formatXaf(promised)} promis et versés`}
              </small>
            </li>
          )
        })}
      </ul>
    </figure>
  )
}

const HEIGHT = 200
const LEFT = 52
const RIGHT = 20
const TOP = 26
const BOTTOM = 28

/** Un point par jour : plusieurs effets du même jour ne font qu'une marche. */
function daily(history: CapitalView['history']): { time: number; total: number }[] {
  const days = new Map<string, { time: number; total: number }>()
  for (const h of history) {
    const date = new Date(h.at)
    days.set(date.toDateString(), { time: date.getTime(), total: h.total_shares })
  }
  return [...days.values()].sort((a, b) => a.time - b.time)
}

function Evolution({ history }: { history: CapitalView['history'] }) {
  const { ref, width } = useWidth<HTMLElement>(460)
  const [now] = useState(Date.now)
  const steps = daily(history)
  const start = steps[0]?.time ?? 0
  // La courbe va jusqu'à aujourd'hui : le total n'a pas bougé depuis le dernier effet.
  const end = Math.max(now, start + 1)
  const max = Math.max(...steps.map((s) => s.total), 1)
  const x = (t: number) => LEFT + ((t - start) / (end - start)) * (width - LEFT - RIGHT)
  const y = (v: number) => HEIGHT - BOTTOM - (v / max) * (HEIGHT - TOP - BOTTOM)
  let path = ''
  steps.forEach((s, i) => {
    path += i === 0 ? `M ${x(s.time)} ${y(s.total)}` : ` H ${x(s.time)} V ${y(s.total)}`
  })
  path += ` H ${x(end)}`
  return (
    <figure ref={ref}>
      <figcaption>Nombre total d'actions dans le temps</figcaption>
      <svg
        width={width}
        height={HEIGHT}
        role="img"
        aria-label="Évolution du capital"
        data-testid="chart-evolution"
      >
        {[0, max / 2, max].map((value) => (
          <g key={value}>
            <line x1={LEFT} x2={width} y1={y(value)} y2={y(value)} className="axis" />
            <text x={LEFT - 10} y={y(value) + 4} className="chart-label" textAnchor="end">
              {count(value)}
            </text>
          </g>
        ))}
        <path d={`${path} V ${y(0)} H ${x(start)} Z`} className="area" />
        <path d={path} className="line serie-1-stroke" fill="none" />
        {steps.map((s, i) => {
          const before = steps[i - 1]?.total
          const change = before === undefined ? s.total : s.total - before
          // Près du bord droit, le texte se lit vers la gauche.
          const late = x(s.time) > width - 130
          return (
            <g key={s.time} className="mark">
              <title>{`${DAY.format(new Date(s.time))} : ${count(s.total)} actions`}</title>
              <circle cx={x(s.time)} cy={y(s.total)} r={5} className="serie-1 point" />
              <text
                x={x(s.time) + (late ? -4 : i === 0 ? 4 : 0)}
                y={y(s.total) - 12}
                className="chart-value"
                textAnchor={late ? 'end' : i === 0 ? 'start' : 'middle'}
              >
                {change > 0 && i > 0 ? `+${count(change)}` : count(change)}
              </text>
            </g>
          )
        })}
        <text x={LEFT} y={HEIGHT - 6} className="chart-label">
          {DAY.format(new Date(start))}
        </text>
        <text x={width - 2} y={HEIGHT - 6} className="chart-label" textAnchor="end">
          Aujourd'hui
        </text>
      </svg>
    </figure>
  )
}
