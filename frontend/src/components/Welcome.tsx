import { useEffect, useState } from 'react'

import { acknowledgeNotice, fetchGuide, type GuideView } from '../api'

function NoticeText({ parts }: { parts: GuideView['notice']['parts'] }) {
  return parts.map((part) => (
    <p key={part.title}>
      <strong>{part.title}.</strong> {part.text}
    </p>
  ))
}

// Première connexion (SPEC §4.9, §11.2) : l'essentiel de la notice d'information (le texte
// complet se déplie, et reste dans le mode d'emploi), puis une visite guidée de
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
              <NoticeText parts={view.notice.summary} />
            </div>
            <details className="welcome-full" data-testid="notice-full">
              <summary>Lire la notice complète</summary>
              <NoticeText parts={view.notice.parts} />
            </details>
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
