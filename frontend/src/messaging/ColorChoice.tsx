import type { TeamColor } from './api'
import { TEAM_COLORS } from './colors'

export default function ColorChoice({
  color,
  onChange,
}: {
  color: TeamColor
  onChange: (color: TeamColor) => void
}) {
  return (
    <fieldset className="color-choice">
      <legend>Couleur</legend>
      {TEAM_COLORS.map(({ value, label }) => (
        <label key={value} title={label}>
          <input
            type="radio"
            name="team-color"
            className="sr-only"
            checked={color === value}
            onChange={() => onChange(value)}
          />
          <span className="team-logo" data-color={value} aria-hidden />
          <span className="sr-only">{label}</span>
        </label>
      ))}
    </fieldset>
  )
}
