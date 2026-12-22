import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  confirmFactorReset,
  executeFactorReset,
  fetchFactorResetPeople,
  fetchFactorResets,
  NotSignedInError,
  openFactorReset,
  type FactorReset,
  type FactorResetList,
} from '../api'
import Help from '../components/Help'
import NewItem from '../components/NewItem'
import PageHeader from '../components/PageHeader'
import { RecordRow, RecordSheet } from '../components/Records'
import { formatDay } from '../format'

// Réinitialisation des facteurs (ADR-0052, #70) : l'administrateur technique ouvre une demande,
// le Président (ou deux fondateurs pour un rôle sensible) confirme l'identité en face à face ou
// en visio, puis l'administrateur exécute. Jamais une seule personne ; jamais pour soi-même.

const STATUS: Record<FactorReset['status'], { label: string; tone: string }> = {
  waiting: { label: 'Identité à confirmer', tone: 'attente' },
  ready: { label: 'Prête à exécuter', tone: 'info' },
  executed: { label: 'Faite', tone: 'ok' },
  expired: { label: 'Échue', tone: 'ko' },
}

const METHOD: Record<string, string> = { in_person: 'en face à face', video: 'en visio' }

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'reauthentication_required')
      return 'Action sensible : reconnectez-vous avec votre passkey, puis recommencez.'
    if (error.code === 'factor_reset_blocked')
      return 'Bloqué : il n’y a personne pour confirmer l’identité de cette personne.'
    if (error.code === 'factor_reset_open') return 'Une demande est déjà en cours pour elle.'
    if (error.code === 'factor_reset_refused') return 'Cette action ne vous est pas ouverte.'
    if (error.code === 'accounts_unavailable')
      return 'Zitadel n’a pas tout réinitialisé. Rien n’est annoncé comme fait : réessayez.'
    if (error.status === 422) return 'Vérifiez les champs : la personne et pourquoi.'
    if (error.status === 403) return 'Cette action ne vous est pas ouverte.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; list: FactorResetList }
  | { type: 'signed-out' }
  | { type: 'error' }

function status(reset: FactorReset) {
  return { ...STATUS[reset.status], testId: 'factor-reset-status' }
}

function who(reset: FactorReset): string {
  return reset.confirmed_by_role === 'founders'
    ? 'Deux fondateurs confirment son identité.'
    : 'Le Président confirme son identité.'
}

export default function FactorResets() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)
  const [openId, setOpenId] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    fetchFactorResets(controller.signal)
      .then((list) => setState({ type: 'ready', list }))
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
      setState({ type: 'ready', list: await fetchFactorResets() })
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  const detail =
    state.type === 'ready' ? (state.list.resets.find((r) => r.id === openId) ?? null) : null

  return (
    <main className="page">
      <PageHeader
        title="Réinitialisations"
        help={<Help section="reinitialisations" />}
        lead="Débloquer une personne qui a perdu toutes ses passkeys, après la vérification de son identité."
        action={
          state.type === 'ready' &&
          state.list.can_open && (
            <NewItem label="Nouvelle demande" testId="factor-reset-new" failure={failure}>
              {(closing) => (
                <OpenForm
                  onSubmit={closing((person: string, reason: string) =>
                    run(() => openFactorReset(person, reason)),
                  )}
                />
              )}
            </NewItem>
          )
        }
      />
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && !detail && (
        <p role="alert" className="notice" data-testid="factor-reset-error">
          {failure}
        </p>
      )}
      {state.type === 'ready' && (
        <>
          {state.list.resets.length === 0 && <p>Aucune demande pour l’instant.</p>}
          {state.list.resets.length > 0 && (
            <div className="panel">
              <ul className="records" data-testid="factor-resets">
                {state.list.resets.map((line) => (
                  <RecordRow
                    key={line.id}
                    testId="factor-reset"
                    title={line.person_name}
                    note={line.reason}
                    date={formatDay(line.opened_at.slice(0, 10))}
                    status={status(line)}
                    onOpen={() => {
                      setFailure(null)
                      setOpenId(line.id)
                    }}
                  />
                ))}
              </ul>
            </div>
          )}
        </>
      )}
      {detail && (
        <ResetSheet
          reset={detail}
          failure={failure}
          onRun={run}
          onClose={() => {
            setFailure(null)
            setOpenId(null)
          }}
        />
      )}
    </main>
  )
}

function OpenForm({ onSubmit }: { onSubmit: (person: string, reason: string) => unknown }) {
  const [people, setPeople] = useState<{ id: string; name: string }[] | null>(null)
  const [person, setPerson] = useState('')
  const [reason, setReason] = useState('')

  useEffect(() => {
    fetchFactorResetPeople()
      .then(setPeople)
      .catch(() => setPeople([]))
  }, [])

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void onSubmit(person, reason.trim())
  }

  return (
    <form className="form" onSubmit={submit} data-testid="factor-reset-form">
      <label>
        Personne
        <select
          value={person}
          required
          onChange={(e) => setPerson(e.target.value)}
          data-testid="factor-reset-person"
        >
          <option value="">{people === null ? 'Chargement…' : 'Choisir…'}</option>
          {(people ?? []).map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Ce qu’elle a perdu
        <input
          value={reason}
          required
          minLength={3}
          maxLength={500}
          placeholder="Téléphone volé, ordinateur changé…"
          onChange={(e) => setReason(e.target.value)}
          data-testid="factor-reset-reason"
        />
      </label>
      <p className="hint">
        Ses sessions seront fermées avant la réinitialisation ; tous les fondateurs seront prévenus
        après. La demande vaut 24 heures.
      </p>
      <button type="submit" className="button" data-testid="factor-reset-open">
        Ouvrir la demande
      </button>
    </form>
  )
}

function ResetSheet({
  reset,
  failure,
  onRun,
  onClose,
}: {
  reset: FactorReset
  failure: string | null
  onRun: (action: () => Promise<unknown>) => Promise<boolean>
  onClose: () => void
}) {
  const [method, setMethod] = useState('in_person')
  const confirmed = reset.confirmations.length

  function confirm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void onRun(() => confirmFactorReset(reset.id, method))
  }

  return (
    <RecordSheet
      testId="factor-reset-sheet"
      title={reset.person_name}
      status={status(reset)}
      failure={failure}
      onClose={onClose}
      facts={[
        ['Ce qu’elle a perdu', reset.reason],
        ['Ouverte par', reset.opened_by_name],
        ['Ouverte le', formatDay(reset.opened_at.slice(0, 10))],
        ['Confirmations', `${confirmed} sur ${reset.needed}. ${who(reset)}`],
        ...(reset.executed_at
          ? ([
              ['Faite le', formatDay(reset.executed_at.slice(0, 10))],
              [
                'Mail à la personne',
                reset.recovery_sent
                  ? 'Envoyé'
                  : 'Non envoyé : renvoyer un lien depuis la console de Zitadel',
              ],
            ] as [string, string][])
          : []),
      ]}
      actions={
        reset.can_execute && (
          <div className="actions">
            <button
              type="button"
              className="button"
              data-testid="factor-reset-execute"
              onClick={() => void onRun(() => executeFactorReset(reset.id))}
            >
              Réinitialiser
            </button>
          </div>
        )
      }
    >
      {reset.blocked_reason && reset.status === 'waiting' && (
        <p role="alert" className="notice" data-testid="factor-reset-blocked">
          Bloqué : {reset.blocked_reason}.
        </p>
      )}
      {reset.can_confirm && (
        <form className="card form" onSubmit={confirm} data-testid="factor-reset-confirm-form">
          <p>
            Vérifiez vous-même que c’est bien elle, en face à face ou en visio, avant de confirmer.
          </p>
          <label>
            Comment
            <select
              value={method}
              onChange={(e) => setMethod(e.target.value)}
              data-testid="factor-reset-method"
            >
              <option value="in_person">En face à face</option>
              <option value="video">En visio</option>
            </select>
          </label>
          <button type="submit" className="button" data-testid="factor-reset-confirm">
            Je confirme son identité
          </button>
        </form>
      )}
      {confirmed > 0 && (
        <section>
          <h3>Identité confirmée</h3>
          <ul data-testid="factor-reset-confirmations">
            {reset.confirmations.map((item, index) => (
              <li key={index}>
                {item.name}, {METHOD[item.method] ?? item.method}, le{' '}
                {formatDay(item.confirmed_at.slice(0, 10))}
              </li>
            ))}
          </ul>
        </section>
      )}
    </RecordSheet>
  )
}
