import { useEffect, useState } from 'react'

import { fetchGuide, NotSignedInError, type GuideView } from '../api'
import PageHeader from '../components/PageHeader'

// Mode d'emploi (SPEC §4.9) : un seul guide, filtré par le serveur selon les droits de la
// personne ; chaque section a son ancre, ouverte par l'aide « ? » des pages.

type State =
  | { type: 'loading' }
  | { type: 'ready'; view: GuideView }
  | { type: 'signed-out' }
  | { type: 'error' }

export default function Guide() {
  const [state, setState] = useState<State>({ type: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    fetchGuide(controller.signal)
      .then((view) => setState({ type: 'ready', view }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        setState(error instanceof NotSignedInError ? { type: 'signed-out' } : { type: 'error' })
      })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (state.type !== 'ready') return
    const id = window.location.hash.slice(1)
    if (id) document.getElementById(id)?.scrollIntoView()
  }, [state])

  return (
    <main className="page">
      <PageHeader title="Mode d'emploi" lead="Seules les sections de vos droits sont affichées." />
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && (
        <p>
          <a href="/sign-in">Connectez-vous</a> pour lire le guide.
        </p>
      )}
      {state.type === 'error' && <p role="alert">Le guide est indisponible.</p>}
      {state.type === 'ready' && (
        <>
          <nav className="guide-index" aria-label="Sommaire">
            {state.view.sections.map((section) => (
              <a key={section.id} href={`#${section.id}`}>
                {section.title}
              </a>
            ))}
            <a href="#notice">Vos données personnelles</a>
          </nav>
          {state.view.sections.map((section) => (
            <section
              key={section.id}
              id={section.id}
              className="card guide-section"
              data-testid="guide-section"
            >
              <h2>{section.title}</h2>
              {section.body.map((paragraph) => (
                <p key={paragraph}>{paragraph}</p>
              ))}
              <a href={section.path}>Ouvrir la page</a>
            </section>
          ))}
          <section className="card guide-section" id="notice">
            <h2>
              Vos données personnelles{' '}
              {state.view.notice.provisional && <span className="pill attente">Provisoire</span>}
            </h2>
            {state.view.notice.parts.map((part) => (
              <p key={part.title}>
                <strong>{part.title}.</strong> {part.text}
              </p>
            ))}
          </section>
        </>
      )}
    </main>
  )
}
