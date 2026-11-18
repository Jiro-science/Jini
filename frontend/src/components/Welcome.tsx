import { useEffect, useState } from 'react'

import { acknowledgeNotice, fetchGuide, type GuideView } from '../api'
import { OPEN_TOUR } from '../events'

// Première connexion (SPEC §4.9, §11.2) : la notice d'information, puis une visite guidée de
// quatre étapes adaptée au rôle. « J'ai lu » est enregistré par version de la notice : une
// nouvelle version la fait relire. Hors session, rien ne s'affiche.
export default function Welcome() {
  const [view, setView] = useState<GuideView | null>(null)
  const [step, setStep] = useState(0)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    fetchGuide(controller.signal)
      .then((guide) => {
        if (!guide.notice.acknowledged) setView(guide)
      })
      .catch(() => undefined)
    return () => controller.abort()
  }, [])

  // Visite guidée relancée à la demande (bouton boussole de la barre du haut).
  useEffect(() => {
    const open = () => {
      fetchGuide()
        .then((guide) => {
          setView(guide)
          setStep(guide.tour.length > 0 ? 1 : 0)
        })
        .catch(() => undefined)
    }
    window.addEventListener(OPEN_TOUR, open)
    return () => window.removeEventListener(OPEN_TOUR, open)
  }, [])

  if (!view) return null
  const last = view.tour.length
  const current = step === 0 ? undefined : view.tour[step - 1]

  async function finish() {
    try {
      await acknowledgeNotice()
      setView(null)
    } catch {
      setFailed(true)
    }
  }

  return (
    <div className="welcome-backdrop">
      <div
        className="welcome card"
        role="dialog"
        aria-modal="true"
        aria-labelledby="welcome-title"
        data-testid="welcome"
      >
        {current === undefined ? (
          <>
            <h2 id="welcome-title">
              Vos données dans Jini{' '}
              {view.notice.provisional && <span className="pill attente">Provisoire</span>}
            </h2>
            <div data-testid="notice">
              {view.notice.parts.map((part) => (
                <p key={part.title}>
                  <strong>{part.title}.</strong> {part.text}
                </p>
              ))}
            </div>
          </>
        ) : (
          <>
            <p className="welcome-count">
              Étape {step} sur {last}
            </p>
            <h2 id="welcome-title">{current.title}</h2>
            <p data-testid="tour-step">{current.text}</p>
          </>
        )}
        {failed && <p role="alert">L'enregistrement a échoué. Réessayez.</p>}
        <div className="welcome-actions">
          {step > 0 && (
            <button type="button" className="button secondary" onClick={() => setStep(step - 1)}>
              Précédent
            </button>
          )}
          {step < last ? (
            <button
              type="button"
              className="button"
              data-testid="welcome-next"
              onClick={() => setStep(step + 1)}
            >
              {step === 0 ? "J'ai lu, continuer" : 'Suivant'}
            </button>
          ) : (
            <button
              type="button"
              className="button"
              data-testid="welcome-done"
              onClick={() => void finish()}
            >
              Commencer
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
