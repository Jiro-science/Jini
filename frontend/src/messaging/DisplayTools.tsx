import { useState } from 'react'

import Icon, { type IconName } from '../components/Icon'
import { returnToJini, switchTo, type Display } from './display'

const CHOICES: { to: Display; label: string; icon: IconName }[] = [
  { to: 'full', label: 'Plein écran', icon: 'expand' },
  { to: 'panel', label: 'Panneau', icon: 'panel' },
  { to: 'window', label: 'Fenêtre', icon: 'window' },
]

/** Plein écran, panneau ou fenêtre à part : le choix reste en haut de la messagerie. */
export default function DisplayTools({
  display,
  onClose,
}: {
  display: Display
  /** Panneau seulement : le ferme. */
  onClose?: () => void
}) {
  const [problem, setProblem] = useState<string | null>(null)
  if (display === 'window')
    return (
      <button
        type="button"
        className="button secondary display-return"
        onClick={returnToJini}
        data-testid="display-return"
      >
        <Icon name="panel" />
        Remettre dans Jini
      </button>
    )
  return (
    <div className="display-tools" data-display={display} role="group" aria-label="Affichage">
      {CHOICES.filter((c) => display === 'full' || c.to !== 'panel').map((choice) => (
        <button
          key={choice.to}
          type="button"
          title={choice.label}
          aria-pressed={choice.to === display}
          onClick={() =>
            choice.to !== display &&
            setProblem(
              switchTo(display, choice.to) ??
                (display === 'panel' && choice.to === 'window' ? (onClose?.(), null) : null),
            )
          }
          data-testid={`display-${choice.to}`}
        >
          <Icon name={choice.icon} />
          <span>{choice.label}</span>
        </button>
      ))}
      {onClose && (
        <button
          type="button"
          title="Fermer la messagerie"
          onClick={onClose}
          data-testid="display-close"
        >
          <Icon name="close" />
          <span>Fermer la messagerie</span>
        </button>
      )}
      {problem && (
        <p className="notice display-problem" role="alert">
          {problem}
        </p>
      )}
    </div>
  )
}
