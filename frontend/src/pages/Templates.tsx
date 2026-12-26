import { useEffect, useState, type FormEvent } from 'react'

import {
  addTemplate,
  ApiError,
  createFromTemplate,
  fetchTemplates,
  NotSignedInError,
  templateFileUrl,
  uploadFile,
  validateTemplate,
  type StoredFile,
  type TemplateItem,
  type TemplateList,
} from '../api'
import Dialog from '../components/Dialog'
import DocumentReady from '../components/DocumentReady'
import { DateField, FormFoot } from '../components/Fields'
import FileDrop from '../components/FileDrop'
import Help from '../components/Help'
import NewItem from '../components/NewItem'
import PageHeader from '../components/PageHeader'
import ReasonForm from '../components/ReasonForm'
import { RecordRow } from '../components/Records'
import { formatXaf } from '../format'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import Waiting from '../components/Waiting'

// Modèles de documents (SPEC §6.H, ADR-0048) : un modèle est un fichier Word avec des champs.
// Jini en fait un formulaire, le remplit et rend un PDF, à faire signer ou à ranger. Tant que le
// Président n'a pas validé la version, le document porte « PROVISOIRE ».

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'reauthentication_required')
      return "Rien n'a été enregistré : confirmez d'abord que c'est bien vous."
    if (error.code?.startsWith('template_') && error.reason) return error.reason
    if (error.code === 'conversion_unavailable' || error.code === 'conversion_failed')
      return 'La mise en PDF ne répond pas. Réessayez dans un instant.'
    if (error.status === 415) return 'Un modèle est un fichier Word (.docx), sans macro.'
    if (error.status === 422) return 'Vérifiez les champs, et un pourquoi d’au moins 3 caractères.'
    if (error.status === 403) return 'Cette action ne vous est pas ouverte.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; list: TemplateList }
  | { type: 'signed-out' }
  | { type: 'forbidden' }
  | { type: 'error' }

function statusOf(item: TemplateItem) {
  return item.status === 'validated'
    ? { label: 'Validé', tone: 'ok' }
    : { label: 'Provisoire', tone: 'attente' }
}

export default function Templates() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)
  const [openCode, setOpenCode] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    show(
      () => fetchTemplates(controller.signal),
      (list) => setState({ type: 'ready', list }),
    ).catch((error: unknown) => {
      if (controller.signal.aborted) return
      if (error instanceof NotSignedInError) setState({ type: 'signed-out' })
      else if (error instanceof ApiError && error.status === 403) setState({ type: 'forbidden' })
      else setState({ type: 'error' })
    })
    return () => controller.abort()
  }, [])

  async function run(action: () => Promise<unknown>): Promise<boolean> {
    setFailure(null)
    try {
      await action()
      setState({ type: 'ready', list: await fetchTemplates() })
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  const opened =
    state.type === 'ready' ? state.list.templates.find((t) => t.code === openCode) : undefined

  return (
    <main className="page">
      <PageHeader
        title="Modèles de documents"
        help={<Help section="modeles" />}
        lead="Choisissez un modèle, remplissez-le, le PDF est prêt."
        action={
          state.type === 'ready' && (
            <NewItem
              label="Ajouter un modèle"
              testId="template-new"
              done="Le modèle est ajouté."
              failure={failure}
            >
              {(closing) => (
                <VersionForm
                  onSubmit={closing((file: File, name: string, why: string) =>
                    run(() => sendVersion(null, file, name, why)),
                  )}
                />
              )}
            </NewItem>
          )
        }
      />
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && <SignedOut />}
      {state.type === 'forbidden' && <p role="alert">Les modèles ne vous sont pas ouverts.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {state.type === 'ready' && (
        <div className="panel">
          <ul className="records" data-testid="templates">
            {state.list.templates.map((t) => (
              <RecordRow
                key={t.code}
                testId="template"
                title={t.name}
                note={t.help}
                status={statusOf(t)}
                onOpen={() => {
                  setFailure(null)
                  setOpenCode(t.code)
                }}
              />
            ))}
          </ul>
        </div>
      )}
      {state.type === 'ready' && opened && (
        <TemplateWindow
          key={opened.code}
          item={opened}
          list={state.list}
          failure={failure}
          run={run}
          onFailure={(error) => setFailure(error === null ? null : message(error))}
          onClose={() => setOpenCode(null)}
        />
      )}
    </main>
  )
}

async function sendVersion(code: string | null, file: File, name: string, why: string) {
  const stored = await uploadFile(file)
  await addTemplate({ code, name, rationale: why, file_id: stored.id })
}

function TemplateWindow({
  item,
  list,
  failure,
  run,
  onFailure,
  onClose,
}: {
  item: TemplateItem
  list: TemplateList
  failure: string | null
  run: (action: () => Promise<unknown>) => Promise<boolean>
  onFailure: (error: unknown) => void
  onClose: () => void
}) {
  const [mode, setMode] = useState<'fill' | 'replace' | 'validate'>('fill')
  const [made, setMade] = useState<{ file: StoredFile; title: string } | null>(null)

  return (
    <Dialog label={item.name} onClose={onClose} testId="template-window">
      <div className="window-body">
        <h2>{item.name}</h2>
        {failure && (
          <p role="alert" className="notice" data-testid="template-error">
            {failure}
          </p>
        )}
        {made ? (
          <DocumentReady
            file={made.file}
            title={made.title}
            testId="template-made"
            onFailure={onFailure}
          />
        ) : mode === 'replace' ? (
          <>
            <p>
              Téléchargez le modèle, modifiez-le dans Word, puis renvoyez-le. Un champ s'écrit{' '}
              <code>{'{{ nom_du_champ }}'}</code>.
            </p>
            <VersionForm
              name={item.name}
              onSubmit={async (file, name, why) => {
                const ok = await run(() => sendVersion(item.code, file, name, why))
                if (ok) setMode('fill')
                return ok
              }}
            />
          </>
        ) : mode === 'validate' ? (
          <ReasonForm
            label="Qui l'a relu, et quand"
            name="rationale"
            submit="Valider le modèle"
            testId="template-validate-submit"
            onSubmit={(why) => run(() => validateTemplate(item.code, item.version, why))}
            onBack={() => setMode('fill')}
          />
        ) : item.source ? (
          <p>
            Cet acte se remplit tout seul depuis le registre : ouvrez{' '}
            {item.source === 'decision' ? (
              <>
                une décision dans <a href="/decisions">Décisions</a>
              </>
            ) : (
              <>
                une cession dans <a href="/capital">Capital</a>
              </>
            )}
            , puis créez l'acte.
          </p>
        ) : item.payslip ? (
          <p>
            Cette fiche se remplit toute seule avec le fichier du comptable, dans{' '}
            <a href="/paie">Paie</a>.
          </p>
        ) : (
          <FillForm
            key={item.version}
            item={item}
            list={list}
            onSubmit={async (title, values) => {
              onFailure(null)
              try {
                setMade({ file: await createFromTemplate(item.code, title, values), title })
              } catch (error) {
                onFailure(error)
              }
            }}
          />
        )}
        {!made && (
          <div className="template-foot">
            {item.status === 'provisional' && (
              <p>
                Modèle provisoire : le PDF porte la mention « PROVISOIRE, à valider » jusqu'à la
                validation du Président.
              </p>
            )}
            <div className="text-actions">
              <a href={templateFileUrl(item.code)} download data-testid="template-download">
                Télécharger le Word
              </a>
              {mode !== 'replace' && (
                <button
                  type="button"
                  onClick={() => setMode('replace')}
                  data-testid="template-replace"
                >
                  Changer le modèle
                </button>
              )}
              {mode !== 'validate' && list.can_validate && item.status === 'provisional' && (
                <button
                  type="button"
                  onClick={() => setMode('validate')}
                  data-testid="template-validate"
                >
                  Valider ce modèle
                </button>
              )}
              {mode !== 'fill' && (
                <button type="button" onClick={() => setMode('fill')}>
                  Revenir au formulaire
                </button>
              )}
            </div>
          </div>
        )}
      </div>
    </Dialog>
  )
}

function VersionForm({
  name = '',
  onSubmit,
}: {
  name?: string
  onSubmit: (file: File, name: string, why: string) => Promise<boolean>
}) {
  const [file, setFile] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    if (!file) return
    setBusy(true)
    await onSubmit(file, String(data.get('name')), String(data.get('why')))
    setBusy(false)
  }

  return (
    <form className="form" onSubmit={(e) => void submit(e)} data-testid="template-version">
      {!name && <h2>Ajouter un modèle</h2>}
      <label className="lead-field">
        Nom du modèle
        <input
          name="name"
          required
          minLength={2}
          maxLength={80}
          defaultValue={name}
          placeholder="Ex. : Contrat de travail"
          data-first
        />
      </label>
      <FileDrop
        label="Fichier Word (.docx)"
        hint="Les champs à remplir s'écrivent {{ nom_du_champ }}."
        accept=".docx"
        required
        files={file ? [file] : []}
        onFiles={([chosen]) => setFile(chosen ?? null)}
        testId="template-file"
      />
      <label>
        Pourquoi
        <input name="why" required minLength={3} maxLength={500} />
      </label>
      <FormFoot
        outcome="Ses documents portent « PROVISOIRE » tant que le modèle n'est pas validé."
        submit="Enregistrer le modèle"
        busy={busy}
        testId="template-submit"
      />
    </form>
  )
}

function today(): string {
  const now = new Date()
  return new Date(now.getTime() - now.getTimezoneOffset() * 60_000).toISOString().slice(0, 10)
}

// Ce que Jini sait déjà est prérempli et reste modifiable.
function initialValues(item: TemplateItem, list: TemplateList): Record<string, string> {
  const known: Record<string, string> = {
    representant: list.representative ?? '',
    fonction_representant: list.representative ? 'Président' : '',
    date_du_jour: today(),
  }
  return Object.fromEntries(item.fields.map((f) => [f.name, known[f.name] ?? '']))
}

// Une période ne finit pas avant d'avoir commencé.
const STARTS: Record<string, string> = { date_retour: 'date_depart', date_fin: 'date_debut' }

/** Valeur écrite dans le document : date en chiffres, montant avec ses espaces et XAF. */
function written(kind: string, value: string): string {
  if (kind === 'date' && /^\d{4}-\d\d-\d\d$/.test(value))
    return value.split('-').reverse().join('/')
  const digits = value.replace(/\s/g, '')
  if (kind === 'amount' && /^\d+$/.test(digits)) return formatXaf(digits)
  return value.trim()
}

function FillForm({
  item,
  list,
  onSubmit,
}: {
  item: TemplateItem
  list: TemplateList
  onSubmit: (title: string, values: Record<string, string>) => Promise<void>
}) {
  const [values, setValues] = useState(() => initialValues(item, list))
  const [title, setTitle] = useState(item.name)
  const [busy, setBusy] = useState(false)
  const person = item.fields.find((f) => f.name === 'nom_employe')

  function choose(name: string) {
    const found = list.people.find((p) => p.name === name)
    setValues({
      ...values,
      nom_employe: name,
      ...('pole' in values && found?.department ? { pole: found.department } : {}),
    })
    if (found) setTitle(`${item.name}, ${name}`)
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    const ready = item.fields.map((f) => [f.name, written(f.kind, values[f.name] ?? '')])
    await onSubmit(title.trim(), Object.fromEntries(ready) as Record<string, string>)
    setBusy(false)
  }

  return (
    <form className="form" onSubmit={(e) => void submit(e)} data-testid="template-fill">
      {person && (
        <label>
          {person.label}
          <input
            name="nom_employe"
            list="template-people"
            required
            value={values.nom_employe ?? ''}
            onChange={(e) => choose(e.target.value)}
          />
          <datalist id="template-people">
            {list.people.map((p) => (
              <option key={p.user_id} value={p.name} />
            ))}
          </datalist>
        </label>
      )}
      {item.fields
        .filter((f) => f !== person)
        .map((f) => {
          const common = {
            name: f.name,
            required: true,
            maxLength: 2000,
            value: values[f.name] ?? '',
            onChange: (e: { target: { value: string } }) =>
              setValues({ ...values, [f.name]: e.target.value }),
          }
          if (f.kind === 'date')
            return (
              <DateField
                key={f.name}
                label={f.label}
                name={f.name}
                value={values[f.name] ?? ''}
                onChange={(next) => setValues({ ...values, [f.name]: next })}
                min={values[STARTS[f.name] ?? '']}
                required
              />
            )
          return (
            <label key={f.name}>
              {f.label}
              {f.kind === 'long' ? (
                <textarea rows={3} {...common} />
              ) : (
                <input
                  {...common}
                  inputMode={f.kind === 'amount' ? 'numeric' : undefined}
                  placeholder={f.kind === 'amount' ? 'En XAF' : undefined}
                />
              )}
            </label>
          )
        })}
      <label>
        Nom du document
        <input
          name="title"
          required
          minLength={2}
          maxLength={160}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
        />
      </label>
      <FormFoot submit="Créer le PDF" busy={busy} testId="template-create" />
    </form>
  )
}
