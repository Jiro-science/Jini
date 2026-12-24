import { useState } from 'react'

import { formatMonth, monthAfter } from '../format'
import Icon from './Icon'
import Popover from './Popover'

const SHORT = new Intl.DateTimeFormat('fr-FR', { month: 'short', timeZone: 'UTC' })
const MONTHS = Array.from({ length: 12 }, (_, i) => ({
  number: String(i + 1).padStart(2, '0'),
  label: SHORT.format(new Date(Date.UTC(2026, i, 1))),
}))

/**
 * Le sélecteur de mois de Jini : « ‹ Décembre 2026 › ». Les flèches changent d'un mois ; un clic
 * sur le mois en propose un autre. `min`, `max` : premier et dernier mois permis (« 2026-12 »).
 */
export function MonthPicker({
  value,
  onChange,
  min,
  max,
  testId,
}: {
  value: string
  onChange: (month: string) => void
  min?: string
  max?: string
  testId: string
}) {
  const allowed = (month: string) => (!min || month >= min) && (!max || month <= max)
  const previous = monthAfter(value, -1)
  const next = monthAfter(value, 1)
  return (
    <div className="month-picker" role="group" aria-label="Mois" data-testid={testId}>
      <button
        type="button"
        aria-label="Mois précédent"
        disabled={!allowed(previous)}
        onClick={() => onChange(previous)}
        data-testid={`${testId}-previous`}
      >
        <Icon name="chevron" />
      </button>
      <Popover
        className="month-current"
        trigger={
          <>
            <span aria-live="polite">{formatMonth(value)}</span>
            <Icon name="chevron" />
          </>
        }
        testId={`${testId}-open`}
      >
        {(close) => (
          <MonthGrid
            value={value}
            allowed={allowed}
            testId={testId}
            onChoose={(month) => {
              close()
              onChange(month)
            }}
          />
        )}
      </Popover>
      <button
        type="button"
        aria-label="Mois suivant"
        disabled={!allowed(next)}
        onClick={() => onChange(next)}
        data-testid={`${testId}-next`}
      >
        <Icon name="chevron" />
      </button>
    </div>
  )
}

function MonthGrid({
  value,
  allowed,
  testId,
  onChoose,
}: {
  value: string
  allowed: (month: string) => boolean
  testId: string
  onChoose: (month: string) => void
}) {
  const [year, setYear] = useState(Number(value.slice(0, 4)))
  return (
    <div className="month-grid">
      <div className="month-year">
        <button
          type="button"
          aria-label="Année précédente"
          disabled={!allowed(`${year - 1}-12`)}
          onClick={() => setYear(year - 1)}
        >
          <Icon name="chevron" />
        </button>
        <strong>{year}</strong>
        <button
          type="button"
          aria-label="Année suivante"
          disabled={!allowed(`${year + 1}-01`)}
          onClick={() => setYear(year + 1)}
        >
          <Icon name="chevron" />
        </button>
      </div>
      {MONTHS.map(({ number, label }) => {
        const month = `${year}-${number}`
        return (
          <button
            key={month}
            type="button"
            aria-label={formatMonth(month)}
            aria-pressed={month === value}
            disabled={!allowed(month)}
            onClick={() => onChoose(month)}
            data-testid={`${testId}-${month}`}
          >
            {label}
          </button>
        )
      })}
    </div>
  )
}

/** « Tous les mois » (`null`) ou un seul, avec le sélecteur de mois. */
export function PeriodChoice({
  month,
  onChange,
  start,
  max,
  testId,
}: {
  month: string | null
  onChange: (month: string | null) => void
  /** Mois montré quand on passe à « Un seul mois ». */
  start: string
  max?: string
  testId: string
}) {
  const [last, setLast] = useState(start)
  const choose = (chosen: string) => {
    setLast(chosen)
    onChange(chosen)
  }
  return (
    <div className="period" data-testid={testId}>
      <span id={`${testId}-label`}>Période</span>
      <div className="segmented" role="radiogroup" aria-labelledby={`${testId}-label`}>
        <label>
          <input
            type="radio"
            checked={month === null}
            onChange={() => onChange(null)}
            name={testId}
          />
          Tous les mois
        </label>
        <label>
          <input
            type="radio"
            checked={month !== null}
            onChange={() => onChange(last)}
            name={testId}
          />
          Un seul mois
        </label>
      </div>
      {month !== null && (
        <MonthPicker value={month} onChange={choose} max={max} testId={`${testId}-month`} />
      )}
    </div>
  )
}
