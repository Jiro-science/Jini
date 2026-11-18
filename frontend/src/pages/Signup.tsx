import { useEffect, useState, type FormEvent } from 'react'

import { ApiError, fetchSignup, submitSignup } from '../api'

// Inscription par lien (#19, SPEC §3.4), sans compte : la personne donne son nom et son
// adresse ; elle reçoit une invitation pour choisir sa passkey. Son compte reste en attente,
// sans aucun accès, jusqu'à ce qu'une décision lui donne une qualité ou une fonction.

const PURPOSES: Record<string, string> = {
  shareholder: 'en tant que futur associé',
  employee: 'en tant que futur collaborateur',
}

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'person_exists') return 'Cette adresse a déjà un compte dans Jini.'
    if (error.code === 'person_invalid') return 'Vérifiez votre prénom, votre nom et votre adresse.'
    if (error.code === 'signup_link_invalid' || error.status === 404)
      return 'Ce lien est invalide, expiré ou déjà utilisé. Demandez-en un nouveau.'
    if (error.status === 429) return 'Trop de tentatives : patientez quelques minutes.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

export default function Signup({ token }: { token: string }) {
  const [purpose, setPurpose] = useState<string | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const [done, setDone] = useState(false)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    fetchSignup(token)
      .then((view) => setPurpose(view.purpose))
      .catch((error: unknown) => setFailure(message(error)))
  }, [token])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    setBusy(true)
    setFailure(null)
    try {
      await submitSignup(token, {
        given_name: String(data.get('given_name') ?? ''),
        family_name: String(data.get('family_name') ?? ''),
        email: String(data.get('email') ?? ''),
      })
      setDone(true)
    } catch (error) {
      setFailure(message(error))
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="page">
      <h1>Inscription à Jini</h1>
      {failure && (
        <p role="alert" className="notice" data-testid="signup-error">
          {failure}
        </p>
      )}
      {done ? (
        <section className="card etat-ok" data-testid="signup-done">
          <h2>Merci, votre inscription est enregistrée</h2>
          <p>
            Vous allez recevoir un mail pour activer votre compte et enregistrer votre passkey (de
            préférence celle de votre téléphone). Votre accès à Jini s’ouvrira dès qu’une décision
            de TaxiPay vous aura donné votre rôle.
          </p>
        </section>
      ) : (
        purpose && (
          <form className="card form" onSubmit={(e) => void submit(e)} data-testid="signup-form">
            <p>Vous êtes invité à rejoindre Jini {PURPOSES[purpose] ?? ''}.</p>
            <label>
              Prénom
              <input name="given_name" required maxLength={80} autoComplete="given-name" />
            </label>
            <label>
              Nom
              <input name="family_name" required maxLength={80} autoComplete="family-name" />
            </label>
            <label>
              Adresse mail
              <input name="email" type="email" required maxLength={254} autoComplete="email" />
            </label>
            <button type="submit" className="button" disabled={busy}>
              M’inscrire
            </button>
          </form>
        )
      )}
    </main>
  )
}
