import { useEffect, useState, type FormEvent } from 'react'

import {
  addVaultDocument,
  ApiError,
  confirmVaultReading,
  fetchVault,
  fetchVaultReaders,
  NotSignedInError,
  uploadFile,
  requestVaultReading,
  vaultLink,
  type VaultDocument,
  type VaultOption,
  type VaultView,
} from '../api'
import NewItem from '../components/NewItem'
import Help from '../components/Help'
import { VAULT_LABELS } from '../labels'
import { formatDay } from '../format'
import { idInAddress } from '../messaging/share'
import PageHeader from '../components/PageHeader'
import { RecordRow, RecordSheet } from '../components/Records'
import { takeReadyDocument, type ReadyDocument } from '../readyDocument'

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
    if (error.code === 'reading_not_opened') return 'Ouvrez d’abord le document, puis confirmez.'
    if (error.code === 'reading_due_invalid') return 'Choisissez une échéance dans les 6 mois.'
    if (error.code === 'reading_refused')
      return 'Demande refusée : choisissez des personnes qui voient déjà ce document.'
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
  const [ready] = useState(takeReadyDocument)
  const [openId, setOpenId] = useState(idInAddress)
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
      <PageHeader
        title="Documents"
        help={<Help section="coffre-fort" />}
        lead="Les documents officiels de l’entreprise."
        action={
          state.type === 'ready' &&
          state.view.can_add && (
            <NewItem
              label="Ajouter un document"
              testId="vault-new"
              failure={failure}
              initiallyOpen={ready !== null}
            >
              {(closing) => (
                <AddForm
                  ready={ready}
                  view={state.view}
                  onSubmit={closing((body: Record<string, unknown>) =>
                    run(() => addVaultDocument(body)),
                  )}
                  onError={(error) => setFailure(message(error))}
                />
              )}
            </NewItem>
          )
        }
      />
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
          {state.view.documents.length > 0 && (
            <div className="panel">
              <ul className="records" data-testid="vault">
                {state.view.documents.map((doc) => (
                  <RecordRow
                    key={doc.id}
                    testId="vault-document"
                    title={doc.title}
                    note={VAULT_LABELS[doc.category] ?? doc.category}
                    date={doc.expires_on && formatDay(doc.expires_on)}
                    status={statusOf(doc)}
                    onOpen={() => {
                      setFailure(null)
                      setOpenId(doc.id)
                    }}
                  />
                ))}
              </ul>
            </div>
          )}
          {state.view.documents
            .filter((doc) => doc.id === openId)
            .map((doc) => (
              <DocumentSheet
                key={doc.id}
                doc={doc}
                failure={failure}
                onOpen={(id) => void open(id)}
                onRun={run}
                onClose={() => setOpenId(null)}
              />
            ))}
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

function DocumentSheet({
  doc,
  failure,
  onOpen,
  onRun,
  onClose,
}: {
  doc: VaultDocument
  failure: string | null
  onOpen: (id: string) => void
  onRun: (action: () => Promise<unknown>) => Promise<boolean>
  onClose: () => void
}) {
  return (
    <RecordSheet
      testId="vault-sheet"
      share={{ kind: 'document', id: doc.id }}
      title={doc.title}
      status={statusOf(doc)}
      failure={failure}
      onClose={onClose}
      facts={[
        ['Catégorie', VAULT_LABELS[doc.category] ?? doc.category],
        ['Échéance', doc.expires_on && formatDay(doc.expires_on)],
        [
          'Concerne',
          doc.concerns && (
            <span key="c" data-testid="vault-concerns-name">
              {doc.concerns}
            </span>
          ),
        ],
        [
          'Visible par',
          doc.audience && (
            <span key="a" data-testid="vault-audience">
              {audienceText(doc)}
            </span>
          ),
        ],
        ['Note', doc.note],
      ]}
      actions={
        <div className="actions">
          <button
            type="button"
            className="button"
            data-testid="vault-open"
            onClick={() => onOpen(doc.id)}
          >
            Ouvrir le document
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
      }
    >
      {doc.my_reading && (
        <div className="notice info" data-testid="vault-my-reading">
          <p>
            {KIND[doc.my_reading.kind] ?? 'Lecture demandée'} par {doc.my_reading.requested_by},
            avant le {formatDay(doc.my_reading.due_on)}.
          </p>
          {doc.my_reading.message && <p>« {doc.my_reading.message} »</p>}
          <button
            type="button"
            className="button"
            data-testid="vault-read"
            onClick={() => {
              const id = doc.my_reading?.id
              if (id) void onRun(() => confirmVaultReading(id))
            }}
          >
            J’ai lu
          </button>
        </div>
      )}
      {doc.readings.length > 0 && (
        <section data-testid="vault-readings">
          <h3>Lectures demandées</h3>
          {doc.readings.map((reading) => (
            <div key={reading.id} className="card" data-testid="vault-reading">
              <p>
                {KIND[reading.kind]}, avant le {formatDay(reading.due_on)} :{' '}
                {reading.people.filter((p) => p.read_at).length} sur {reading.people.length} lu
              </p>
              <ul>
                {reading.people.map((person) => (
                  <li key={person.name} data-testid="vault-reader">
                    {person.name} :{' '}
                    {person.read_at
                      ? `lu le ${formatDay(person.read_at.slice(0, 10))}`
                      : 'pas encore lu'}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </section>
      )}
      {doc.can_request_reading && <AskReading doc={doc} onRun={onRun} />}
    </RecordSheet>
  )
}

const KIND: Record<string, string> = {
  procedure: 'Procédure à lire',
  information: 'Information à prendre en compte',
}

function inDays(days: number): string {
  const day = new Date()
  day.setDate(day.getDate() + days)
  return day.toISOString().slice(0, 10)
}

// Demander une lecture (#169) : seulement à qui voit déjà le document ; la liste vient du
// serveur, qui applique la même règle.
function AskReading({
  doc,
  onRun,
}: {
  doc: VaultDocument
  onRun: (action: () => Promise<unknown>) => Promise<boolean>
}) {
  const [people, setPeople] = useState<VaultOption[] | null>(null)
  const [chosen, setChosen] = useState<string[]>([])
  const [kind, setKind] = useState('procedure')
  const [due, setDue] = useState(inDays(7))
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)

  if (people === null)
    return (
      <button
        type="button"
        className="button secondary"
        data-testid="vault-ask"
        onClick={() => {
          fetchVaultReaders(doc.id)
            .then(setPeople)
            .catch(() => setPeople([]))
        }}
      >
        Demander une lecture
      </button>
    )

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    const done = await onRun(() =>
      requestVaultReading(doc.id, {
        kind,
        person_ids: chosen,
        due_on: due,
        message: note.trim() || null,
      }),
    )
    setBusy(false)
    if (done) setPeople(null)
  }

  return (
    <form className="card form" data-testid="vault-ask-form" onSubmit={(e) => void submit(e)}>
      <label>
        Nature
        <select value={kind} onChange={(e) => setKind(e.target.value)} data-testid="vault-ask-kind">
          <option value="procedure">{KIND.procedure}</option>
          <option value="information">{KIND.information}</option>
        </select>
      </label>
      <fieldset className="card">
        <legend>À qui (personnes qui voient déjà ce document)</legend>
        {people.length === 0 && <p>Personne d’autre ne voit ce document.</p>}
        {people.map((person) => (
          <label key={person.id} className="check">
            <input
              type="checkbox"
              data-testid="vault-ask-person"
              checked={chosen.includes(person.id)}
              onChange={() =>
                setChosen(
                  chosen.includes(person.id)
                    ? chosen.filter((id) => id !== person.id)
                    : [...chosen, person.id],
                )
              }
            />{' '}
            {person.name}
          </label>
        ))}
      </fieldset>
      <label>
        Avant le
        <input
          type="date"
          value={due}
          min={inDays(0)}
          max={inDays(180)}
          onChange={(e) => setDue(e.target.value)}
          data-testid="vault-ask-due"
        />
      </label>
      <label>
        Message (facultatif)
        <input value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
      </label>
      <button
        type="submit"
        className="button"
        disabled={busy || chosen.length === 0}
        data-testid="vault-ask-send"
      >
        Envoyer la demande
      </button>
    </form>
  )
}

function statusOf(doc: VaultDocument) {
  return {
    label: VAULT_LABELS[doc.expiry] ?? 'En vigueur',
    tone: TONE[doc.expiry],
    testId: 'vault-expiry',
  }
}

function AddForm({
  view,
  ready,
  onSubmit,
  onError,
}: {
  view: VaultView
  // Document créé depuis un modèle : déjà dans Jini, rien à téléverser.
  ready: ReadyDocument | null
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
    if (!ready && (!(file instanceof File) || file.size === 0)) return
    setBusy(true)
    try {
      const stored = ready ?? (await uploadFile(file as File))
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
        <input name="title" required minLength={2} maxLength={160} defaultValue={ready?.title} />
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
      {!ready && (
        <label>
          Fichier (PDF, Word, image)
          <input type="file" name="file" required data-testid="vault-file" />
        </label>
      )}
      <button type="submit" className="button" disabled={busy} data-testid="vault-add-submit">
        Ajouter au coffre-fort
      </button>
    </form>
  )
}
