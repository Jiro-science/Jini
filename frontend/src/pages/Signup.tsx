import { useEffect, useState, type FormEvent } from 'react'

import { ApiError, fetchSignup, submitSignup } from '../api'
import Gate from '../components/Gate'

// Inscription par lien (#19, SPEC §3.4), sans compte : prénom, nom, adresse. Le compte reste en
// attente, sans aucun accès, jusqu'à une décision qui lui donne un rôle.

const PURPOSES: Record<string, string> = {
  shareholder: 'Vous êtes invité comme futur associé.',
  employee: 'Vous êtes invité comme futur collaborateur.',
}

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'person_exists') return 'Cette adresse a déjà un compte dans Jini.'
    if (error.code === 'person_invalid') return 'Vérifiez votre prénom, votre nom et votre adresse.'
    if (error.code === 'signup_link_invalid' || error.status === 404)
      return 'Ce lien est expiré, déjà utilisé ou inconnu. Demandez-en un nouveau.'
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
    const value = (name: string) => String(data.get(name) ?? '').trim()
    setBusy(true)
    setFailure(null)
    try {
      await submitSignup(token, {
        given_name: value('given_name'),
        family_name: value('family_name'),
        email: value('email'),
      })
      setDone(true)
    } catch (error) {
      setFailure(message(error))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Gate
      title={done ? 'Votre inscription est enregistrée' : 'Rejoindre Jini'}
      lead={done ? undefined : purpose ? PURPOSES[purpose] : undefined}
    >
      {failure && (
        <p role="alert" className="notice" data-testid="signup-error">
          {failure}
        </p>
      )}
      {done && (
        <div data-testid="signup-done">
          <p>Un mail arrive pour activer votre compte, de préférence avec votre téléphone.</p>
          <p>Votre accès s'ouvrira dès qu'une décision de TaxiPay vous aura donné votre rôle.</p>
        </div>
      )}
      {!done && purpose && (
        <form className="form" onSubmit={(e) => void submit(e)} data-testid="signup-form">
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
            {busy ? 'Envoi…' : "M'inscrire"}
          </button>
        </form>
      )}
    </Gate>
  )
}
