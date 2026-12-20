import { useState, type FormEvent } from 'react'

import { ApiError, createSignupLink, registerEmployee, type Department } from '../api'
import { formatLongDay } from '../format'

// Arrivées (#19) : un lien d'inscription (finance, Président), ou un employé inscrit par
// l'administrateur technique. Aucun des deux ne donne de pouvoir.

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'reauthentication_required')
      return 'Action sensible : reconnectez-vous avec votre passkey, puis recommencez.'
    if (error.code === 'person_exists') return 'Cette adresse a déjà un compte dans Jini.'
    if (error.code === 'person_invalid') return 'Prénom, nom ou adresse invalide.'
    if (error.code === 'accounts_unavailable') return 'Les comptes ne répondent pas. Réessayez.'
    if (error.status === 403) return 'Cette action ne vous est pas ouverte.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

export function SignupLinkForm() {
  const [link, setLink] = useState<{ url: string; expires_at: string } | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    setFailure(null)
    try {
      setLink(await createSignupLink(String(data.get('purpose')), String(data.get('note') ?? '')))
    } catch (error) {
      setFailure(message(error))
    }
  }

  if (link) {
    const full = `${window.location.origin}${link.url}`
    return (
      <div className="form" data-testid="signup-link-url">
        <h2>Le lien est prêt</h2>
        <p>
          Envoyez-le à la personne. Il sert une fois, jusqu'au {formatLongDay(link.expires_at)}.
        </p>
        <label>
          Lien d'inscription
          <input readOnly value={full} onFocus={(e) => e.currentTarget.select()} />
        </label>
        <button
          type="button"
          className="button"
          onClick={() =>
            void navigator.clipboard
              ?.writeText(full)
              .then(() => setCopied(true))
              .catch(() => setFailure('Copiez le lien à la main.'))
          }
        >
          {copied ? 'Copié' : 'Copier le lien'}
        </button>
        {failure && <p role="alert">{failure}</p>}
      </div>
    )
  }
  return (
    <form className="form" onSubmit={(e) => void create(e)} data-testid="signup-link">
      <h2>Inviter par un lien</h2>
      <p>La personne s'inscrit elle-même. Elle n'a aucun accès avant une décision.</p>
      <label>
        Pour
        <select name="purpose" defaultValue="employee">
          <option value="employee">Un futur collaborateur</option>
          <option value="shareholder">Un futur associé</option>
        </select>
      </label>
      <label>
        Note pour vous (facultative)
        <input name="note" maxLength={160} />
      </label>
      {failure && <p role="alert">{failure}</p>}
      <button type="submit" className="button">
        Créer le lien
      </button>
    </form>
  )
}

export function EmployeeForm({
  departments,
  onDone,
}: {
  departments: Department[]
  onDone: () => void
}) {
  const [failure, setFailure] = useState<string | null>(null)
  const [done, setDone] = useState<string | null>(null)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    const value = (name: string) => String(data.get(name) ?? '').trim()
    setFailure(null)
    try {
      const { invited } = await registerEmployee({
        given_name: value('given_name'),
        family_name: value('family_name'),
        email: value('email'),
        department_id: value('department_id'),
      })
      setDone(
        invited
          ? `${value('given_name')} est inscrit et reçoit son invitation par mail.`
          : `${value('given_name')} est inscrit. Son invitation n'est pas partie : prévenez-le.`,
      )
      onDone()
    } catch (error) {
      setFailure(message(error))
    }
  }

  if (done)
    return (
      <div className="form" data-testid="employee-done">
        <h2>C'est fait</h2>
        <p>{done}</p>
      </div>
    )
  return (
    <form className="form" onSubmit={(e) => void submit(e)} data-testid="employee-form">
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
      {failure && <p role="alert">{failure}</p>}
      <button type="submit" className="button">
        Inscrire et inviter
      </button>
    </form>
  )
}
