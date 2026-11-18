import { useState, type FormEvent } from 'react'

import { ApiError, createSignupLink, registerEmployee, type Department } from '../api'

// Arrivées (#19) : lien d'inscription à durée limitée (finance, Président) et inscription d'un
// employé sans pouvoir (administrateur technique, à la demande du Président).

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'reauthentication_required')
      return 'Action sensible : reconnectez-vous avec votre passkey, puis recommencez.'
    if (error.code === 'person_exists') return 'Cette adresse a déjà un compte dans Jini.'
    if (error.code === 'person_invalid') return 'Prénom, nom ou adresse invalide.'
    if (error.code === 'accounts_unavailable')
      return 'Création du compte impossible pour l’instant.'
    if (error.status === 403) return 'Cette action ne vous est pas ouverte.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

export function SignupLinkCard() {
  const [purpose, setPurpose] = useState<'shareholder' | 'employee'>('shareholder')
  const [note, setNote] = useState('')
  const [link, setLink] = useState<{ url: string; expires_at: string } | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)

  async function create() {
    setFailure(null)
    setCopied(false)
    try {
      setLink(await createSignupLink(purpose, note))
    } catch (error) {
      setFailure(message(error))
    }
  }

  const full = link ? `${window.location.origin}${link.url}` : ''
  return (
    <section className="card form" data-testid="signup-link">
      <h2>Inviter une personne non listée</h2>
      <p>
        <small>
          Le lien est à usage unique et expire ; le compte créé reste sans accès jusqu’à une
          décision qui lui donne son rôle.
        </small>
      </p>
      <label>
        Pour
        <select
          value={purpose}
          onChange={(e) => setPurpose(e.target.value as 'shareholder' | 'employee')}
        >
          <option value="shareholder">Un futur associé</option>
          <option value="employee">Un futur collaborateur</option>
        </select>
      </label>
      <label>
        Note (facultative, pour vous)
        <input value={note} maxLength={160} onChange={(e) => setNote(e.target.value)} />
      </label>
      <button type="button" className="button" onClick={() => void create()}>
        Créer le lien
      </button>
      {failure && <p role="alert">{failure}</p>}
      {link && (
        <div data-testid="signup-link-url">
          <p>
            <small>Valable jusqu’au {new Date(link.expires_at).toLocaleDateString('fr-FR')}</small>
          </p>
          <input readOnly value={full} onFocus={(e) => e.currentTarget.select()} />
          <button
            type="button"
            className="button secondary"
            onClick={() => void navigator.clipboard?.writeText(full).then(() => setCopied(true))}
          >
            {copied ? 'Copié' : 'Copier le lien'}
          </button>
        </div>
      )}
    </section>
  )
}

export function EmployeeForm({ departments }: { departments: Department[] }) {
  const [failure, setFailure] = useState<string | null>(null)
  const [done, setDone] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const data = new FormData(form)
    setFailure(null)
    setDone(false)
    try {
      await registerEmployee({
        given_name: String(data.get('given_name') ?? ''),
        family_name: String(data.get('family_name') ?? ''),
        email: String(data.get('email') ?? ''),
        department_id: String(data.get('department_id') ?? ''),
      })
      form.reset()
      setDone(true)
    } catch (error) {
      setFailure(message(error))
    }
  }

  return (
    <form className="card form" onSubmit={(e) => void submit(e)} data-testid="employee-form">
      <h2>Inscrire un employé</h2>
      <label>
        Prénom
        <input name="given_name" required maxLength={80} />
      </label>
      <label>
        Nom
        <input name="family_name" required maxLength={80} />
      </label>
      <label>
        Adresse mail
        <input name="email" type="email" required maxLength={254} />
      </label>
      <label>
        Pôle
        <select name="department_id" required defaultValue="">
          <option value="" disabled>
            Choisir…
          </option>
          {departments
            .filter((d) => d.active)
            .map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
        </select>
      </label>
      <button type="submit" className="button">
        Inscrire et inviter
      </button>
      {failure && <p role="alert">{failure}</p>}
      {done && <p className="notice">Employé inscrit ; son invitation est partie.</p>}
    </form>
  )
}
