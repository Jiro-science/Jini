import { useEffect, useState } from 'react'

import { fetchGuide, NotSignedInError, type GuideSection, type GuideView } from '../api'
import Icon from '../components/Icon'
import PageHeader from '../components/PageHeader'
import SearchBox from '../components/SearchBox'
import { matches } from '../search'
import { show } from '../memory'
import Waiting from '../components/Waiting'

// Mode d'emploi (SPEC §4.9) : écrit pour quelqu'un qui découvre Jini. Des questions rangées par
// rubrique, une seule réponse ouverte à la fois. Le serveur n'envoie que ce qui correspond aux
// droits de la personne ; l'aide « ? » d'une page ouvre directement la bonne réponse.

type State =
  | { type: 'loading' }
  | { type: 'ready'; view: GuideView }
  | { type: 'signed-out' }
  | { type: 'error' }

const NOTICE = 'notice'
const anchor = () => window.location.hash.slice(1)

export default function Guide() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [open, setOpen] = useState(anchor)
  const [query, setQuery] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    show(
      () => fetchGuide(controller.signal),
      (view) => setState({ type: 'ready', view }),
    ).catch((error: unknown) => {
      if (controller.signal.aborted) return
      setState(error instanceof NotSignedInError ? { type: 'signed-out' } : { type: 'error' })
    })
    const follow = () => setOpen(anchor())
    window.addEventListener('hashchange', follow)
    return () => {
      controller.abort()
      window.removeEventListener('hashchange', follow)
    }
  }, [])

  useEffect(() => {
    if (state.type === 'ready' && anchor()) document.getElementById(anchor())?.scrollIntoView()
  }, [state])

  return (
    <main className="page guide">
      <PageHeader title="Mode d'emploi" lead="Que voulez-vous faire ?" />
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && (
        <p>
          <a href="/sign-in">Connectez-vous</a> pour lire le guide.
        </p>
      )}
      {state.type === 'error' && <p role="alert">Le guide est indisponible.</p>}
      {state.type === 'ready' && (
        <>
          <SearchBox
            label="Chercher : dépense, signer, photo…"
            value={query}
            onChange={setQuery}
            testId="guide-search"
          />
          <Topics view={state.view} query={query.trim()} open={open} onToggle={setOpen} />
        </>
      )}
    </main>
  )
}

function Topics({
  view,
  query,
  open,
  onToggle,
}: {
  view: GuideView
  query: string
  open: string
  onToggle: (id: string) => void
}) {
  const found = view.sections.filter(
    (s) => !query || matches(query, [s.title, s.summary, ...s.body, ...s.tips].join(' ')),
  )
  const toggle = (id: string) => onToggle(open === id ? '' : id)
  return (
    <>
      {view.themes.map((theme) => {
        const sections = found.filter((s) => s.theme === theme.id)
        if (sections.length === 0) return null
        return (
          <section key={theme.id} className="panel guide-theme">
            <h2>{theme.title}</h2>
            {sections.map((section) => (
              <Topic
                key={section.id}
                section={section}
                open={open === section.id}
                onToggle={() => toggle(section.id)}
              />
            ))}
          </section>
        )
      })}
      {query && found.length === 0 && (
        <p data-testid="guide-none">Rien pour « {query} ». Essayez un mot plus simple.</p>
      )}
      {!query && (
        <section className="panel guide-theme">
          <h2>Vos données</h2>
          <article className="guide-topic" id={NOTICE}>
            <Question
              title="Ce que Jini sait de vous"
              open={open === NOTICE}
              onToggle={() => toggle(NOTICE)}
            />
            {open === NOTICE && (
              <div className="guide-answer">
                {view.notice.provisional && <span className="pill attente">Provisoire</span>}
                {view.notice.parts.map((part) => (
                  <p key={part.title}>
                    <strong>{part.title}.</strong> {part.text}
                  </p>
                ))}
              </div>
            )}
          </article>
        </section>
      )}
    </>
  )
}

function Question({
  title,
  open,
  onToggle,
}: {
  title: string
  open: boolean
  onToggle: () => void
}) {
  return (
    <h3>
      <button type="button" className="guide-question" aria-expanded={open} onClick={onToggle}>
        {title}
        <Icon name="chevron" />
      </button>
    </h3>
  )
}

function Topic({
  section,
  open,
  onToggle,
}: {
  section: GuideSection
  open: boolean
  onToggle: () => void
}) {
  return (
    <article className="guide-topic" id={section.id} data-testid="guide-section">
      <Question title={section.title} open={open} onToggle={onToggle} />
      {open && (
        <div className="guide-answer" data-testid="guide-answer">
          <p>{section.summary}</p>
          <ol className="guide-steps">
            {section.body.map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ol>
          {section.tips.length > 0 && (
            <div className="guide-tips">
              <strong>Bon à savoir</strong>
              <ul>
                {section.tips.map((tip) => (
                  <li key={tip}>{tip}</li>
                ))}
              </ul>
            </div>
          )}
          <a className="button" href={section.path}>
            Y aller
          </a>
        </div>
      )}
    </article>
  )
}
