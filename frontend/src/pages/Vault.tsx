import { useEffect, useState, type FormEvent } from 'react'

import {
  addVaultDocument,
  ApiError,
  fetchVault,
  NotSignedInError,
  uploadFile,
  vaultLink,
  type VaultDocument,
  type VaultView,
} from '../api'
import Help from '../components/Help'
import { VAULT_LABELS } from '../labels'

// Coffre-fort documentaire (SPEC §6.F) : chaque document a son public (rôles, pôles,
// personnes), pré-rempli selon la catégorie ; la finance et le Président ajoutent ; une nouvelle version remplace l'ancienne, qui reste
// consultable ; échéances en orange puis en rouge. Chaque ouverture est journalisée.

const TONE: Record<string, string> = { expiring: 'attente', expired: 'ko', valid: 'ok' }
// Catégories toujours personnelles, et rôles trop larges pour un document fermé.
const PERSONAL = ['official_id', 'employment_contract']
const BROAD = ['all', 'employee']

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'vault_add_refused')
      return 'Ajout refusé : la finance et le Président ajoutent les documents.'
    if (error.code === 'vault_version_refused')
      return 'Ce document a déjà une version plus récente, ou la catégorie diffère.'
    if (error.code === 'vault_audience_unknown') return 'Un pôle ou une personne n’existe plus.'
    if (error.status === 422) return 'Vérifiez les champs : intitulé et fichier.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; view: VaultView }
  | { type: 'signed-out' }
  | { type: 'error' }

export default function Vault() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    fetchVault(controller.signal)
      .then((view) => setState({ type: 'ready', view }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        setState(error instanceof NotSignedInError ? { type: 'signed-out' } : { type: 'error' })
      })
    return () => controller.abort()
  }, [])

  async function run(action: () => Promise<unknown>): Promise<boolean> {
    setFailure(null)
    try {
      await action()
      setState({ type: 'ready', view: await fetchVault() })
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  async function open(id: string) {
    setFailure(null)
    try {
      window.open(await vaultLink(id), '_blank', 'noopener')
    } catch (error) {
      setFailure(message(error))
    }
  }

  return (
    <main className="page">
      <h1>
        Coffre-fort <Help section="coffre-fort" />
      </h1>
      <p className="subtitle">Jini n’est jamais la seule copie : gardez les originaux.</p>
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && (
        <p role="alert" className="notice" data-testid="vault-error">
          {failure}
        </p>
      )}
      {state.type === 'ready' && (
        <>
          {state.view.documents.length === 0 && <p>Aucun document.</p>}
          <ul className="list" data-testid="vault">
            {state.view.documents.map((doc) => (
              <Document key={doc.id} doc={doc} onOpen={(id) => void open(id)} />
            ))}
          </ul>
          {state.view.can_add && (
            <AddForm
              view={state.view}
              onSubmit={(body) => run(() => addVaultDocument(body))}
              onError={(error) => setFailure(message(error))}
            />
          )}
        </>
      )}
    </main>
  )
}

// Les fondateurs voient toujours tout ; une pièce d'identité leur est réservée.
function audienceText(doc: VaultDocument): string {
  const audience = doc.audience
  if (!audience) return ''
  const parts = [
    ...audience.roles.map((r) => VAULT_LABELS[r] ?? r),
    ...audience.departments.map((d) => `pôle ${d}`),
    ...audience.people,
  ]
  if (doc.concerns)
    return parts.length ? `${doc.concerns}, ${parts.join(', ')}` : `${doc.concerns} seulement`
  return parts.length ? `${parts.join(', ')} et les fondateurs` : 'les fondateurs seulement'
}

function Document({ doc, onOpen }: { doc: VaultDocument; onOpen: (id: string) => void }) {
  const tone = TONE[doc.expiry]
  return (
    <li data-testid="vault-document" className={tone ? `etat-${tone}` : undefined}>
      <div>
        <strong>{doc.title}</strong> · {VAULT_LABELS[doc.category] ?? doc.category}{' '}
        {doc.confidentiality !== 'audience' && (
          <span className="pill">{VAULT_LABELS[doc.confidentiality] ?? doc.confidentiality}</span>
        )}{' '}
        {doc.expires_on && (
          <span className={`pill ${tone ?? ''}`} data-testid="vault-expiry">
            {VAULT_LABELS[doc.expiry]} · {doc.expires_on}
          </span>
        )}
        {doc.note && (
          <>
            <br />
            <small>{doc.note}</small>
          </>
        )}
        {doc.concerns && (
          <>
            <br />
            <small data-testid="vault-concerns-name">Concerne : {doc.concerns}</small>
          </>
        )}
        {doc.audience && (
          <>
            <br />
            <small data-testid="vault-audience">Visible par : {audienceText(doc)}</small>
          </>
        )}
      </div>
      <div className="actions">
        <button
          type="button"
          className="button"
          data-testid="vault-open"
          onClick={() => onOpen(doc.id)}
        >
          Ouvrir
        </button>
        {doc.previous.map((older, index) => (
          <button
            key={older.id}
            type="button"
            className="button secondary"
            onClick={() => onOpen(older.id)}
          >
            Version précédente {doc.previous.length - index}
          </button>
        ))}
      </div>
    </li>
  )
}

function AddForm({
  view,
  onSubmit,
  onError,
}: {
  view: VaultView
  onSubmit: (body: Record<string, unknown>) => Promise<boolean>
  onError: (error: unknown) => void
}) {
  const [busy, setBusy] = useState(false)
  const first = view.categories[0] ?? 'other'
  const [category, setCategory] = useState(first)
  // Public pré-rempli selon la catégorie : un clic suffit pour le garder (porteur, 18/11).
  const [roles, setRoles] = useState<string[]>(view.suggested[first] ?? [])
  const [departments, setDepartments] = useState<string[]>([])
  const [people, setPeople] = useState<string[]>([])
  // Personne concernée : document personnel (porteur, 18/11 : « les infos personnelles doivent
  // le rester »). Sensible : jamais ouvert à tous ni à tous les employés.
  const [concerns, setConcerns] = useState('')
  const [sensitive, setSensitive] = useState(view.sensitive_by_default.includes(first))
  const personal = PERSONAL.includes(category) || concerns !== ''
  const closed = personal || sensitive

  function choose(next: string) {
    setCategory(next)
    const nextSensitive = view.sensitive_by_default.includes(next)
    setSensitive(nextSensitive)
    const suggested = view.suggested[next] ?? []
    setRoles(nextSensitive ? suggested.filter((r) => !BROAD.includes(r)) : suggested)
  }

  function toggle(list: string[], value: string): string[] {
    return list.includes(value) ? list.filter((v) => v !== value) : [...list, value]
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const data = new FormData(form)
    const file = data.get('file')
    if (!(file instanceof File) || file.size === 0) return
    setBusy(true)
    try {
      const stored = await uploadFile(file)
      const done = await onSubmit({
        title: String(data.get('title') ?? ''),
        category,
        roles: closed ? roles.filter((r) => !BROAD.includes(r)) : roles,
        department_ids: departments,
        person_ids: people,
        concerns_user_id: concerns || null,
        sensitive: closed,
        file_id: stored.id,
        expires_on: data.get('expires_on') || null,
        note: data.get('note') || null,
        replaces_id: data.get('replaces_id') || null,
      })
      if (done) {
        form.reset()
        choose(first)
        setDepartments([])
        setPeople([])
        setConcerns('')
      }
    } catch (error) {
      // Téléversement refusé (format, taille) : le dire, jamais en silence.
      onError(error)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="card form" data-testid="vault-add" onSubmit={(e) => void submit(e)}>
      <h2>Ajouter un document</h2>
      <label>
        Intitulé
        <input name="title" required minLength={2} maxLength={160} />
      </label>
      <label>
        Catégorie
        <select value={category} onChange={(e) => choose(e.target.value)}>
          {view.categories.map((c) => (
            <option key={c} value={c}>
              {VAULT_LABELS[c] ?? c}
            </option>
          ))}
        </select>
      </label>
      <label>
        Personne concernée {PERSONAL.includes(category) ? '' : '(document personnel)'}
        <select
          value={concerns}
          required={PERSONAL.includes(category)}
          data-testid="vault-concerns"
          onChange={(e) => setConcerns(e.target.value)}
        >
          <option value="">Aucune : document de l’entreprise</option>
          {view.people.map((person) => (
            <option key={person.id} value={person.id}>
              {person.name}
            </option>
          ))}
        </select>
      </label>
      {!personal && (
        <label className="check">
          <input
            type="checkbox"
            checked={sensitive}
            data-testid="vault-sensitive"
            onChange={(e) => {
              setSensitive(e.target.checked)
              if (e.target.checked) setRoles(roles.filter((r) => !BROAD.includes(r)))
            }}
          />{' '}
          Document sensible : jamais visible par tout le monde
        </label>
      )}
      {
        <fieldset className="card" data-testid="vault-audience-form">
          <legend>
            {personal
              ? 'Qui le voit, en plus de la personne concernée'
              : 'Qui le voit (les fondateurs voient les documents de l’entreprise)'}
          </legend>
          {view.roles
            .filter((role) => !(closed && BROAD.includes(role)))
            .map((role) => (
              <label key={role} className="check">
                <input
                  type="checkbox"
                  checked={roles.includes(role)}
                  onChange={() => setRoles(toggle(roles, role))}
                />{' '}
                {role === 'all' ? 'Tout le monde' : (VAULT_LABELS[role] ?? role)}
              </label>
            ))}
          {view.departments.length > 0 && (
            <details>
              <summary>Des pôles ({departments.length})</summary>
              {view.departments.map((d) => (
                <label key={d.id} className="check">
                  <input
                    type="checkbox"
                    checked={departments.includes(d.id)}
                    onChange={() => setDepartments(toggle(departments, d.id))}
                  />{' '}
                  {d.name}
                </label>
              ))}
            </details>
          )}
          {view.people.length > 0 && (
            <details>
              <summary>Des personnes ({people.length})</summary>
              {view.people.map((person) => (
                <label key={person.id} className="check">
                  <input
                    type="checkbox"
                    checked={people.includes(person.id)}
                    onChange={() => setPeople(toggle(people, person.id))}
                  />{' '}
                  {person.name}
                </label>
              ))}
            </details>
          )}
        </fieldset>
      }
      <label>
        Échéance (facultative)
        <input type="date" name="expires_on" />
      </label>
      <label>
        Remplace
        <select name="replaces_id" defaultValue="">
          <option value="">Aucun document (nouveau)</option>
          {view.documents
            .filter((d) => d.category === category)
            .map((d) => (
              <option key={d.id} value={d.id}>
                {d.title}
              </option>
            ))}
        </select>
      </label>
      <label>
        Note (facultative)
        <input name="note" maxLength={1000} />
      </label>
      <label>
        Fichier (PDF, Word, image)
        <input type="file" name="file" required data-testid="vault-file" />
      </label>
      <button type="submit" className="button" disabled={busy} data-testid="vault-add-submit">
        Ajouter au coffre-fort
      </button>
    </form>
  )
}
