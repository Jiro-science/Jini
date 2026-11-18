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

// Coffre-fort documentaire (SPEC §6.F) : chacun ne voit que les documents de son niveau ; la
// finance et le Président ajoutent ; une nouvelle version remplace l'ancienne, qui reste
// consultable ; échéances en orange puis en rouge. Chaque ouverture est journalisée.

const TONE: Record<string, string> = { expiring: 'attente', expired: 'ko', valid: 'ok' }

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'vault_add_refused')
      return 'Ajout refusé : la finance et le Président ajoutent, à un niveau qu’ils voient ; une pièce d’identité est réservée aux fondateurs.'
    if (error.code === 'vault_version_refused')
      return 'Ce document a déjà une version plus récente, ou la catégorie diffère.'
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

function Document({ doc, onOpen }: { doc: VaultDocument; onOpen: (id: string) => void }) {
  const tone = TONE[doc.expiry]
  return (
    <li data-testid="vault-document" className={tone ? `etat-${tone}` : undefined}>
      <div>
        <strong>{doc.title}</strong> · {VAULT_LABELS[doc.category] ?? doc.category}{' '}
        <span className="pill">{VAULT_LABELS[doc.confidentiality] ?? doc.confidentiality}</span>{' '}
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
  const [category, setCategory] = useState(view.categories[0] ?? 'other')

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
        confidentiality: category === 'official_id' ? 'founders' : data.get('confidentiality'),
        file_id: stored.id,
        expires_on: data.get('expires_on') || null,
        note: data.get('note') || null,
        replaces_id: data.get('replaces_id') || null,
      })
      if (done) form.reset()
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
        <select value={category} onChange={(e) => setCategory(e.target.value)}>
          {view.categories.map((c) => (
            <option key={c} value={c}>
              {VAULT_LABELS[c] ?? c}
            </option>
          ))}
        </select>
      </label>
      {category !== 'official_id' && (
        <label>
          Qui le voit
          <select name="confidentiality" defaultValue="management">
            {view.levels.map((level) => (
              <option key={level} value={level}>
                {VAULT_LABELS[level] ?? level}
              </option>
            ))}
          </select>
        </label>
      )}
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
