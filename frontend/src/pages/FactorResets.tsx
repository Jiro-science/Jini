import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  fetchFactorResets,
  resetFactors,
  type FactorResetList,
  unavailable,
} from '../api'
import Help from '../components/Help'
import { Choice, FormFoot } from '../components/Fields'
import NewItem from '../components/NewItem'
import PageHeader from '../components/PageHeader'
import { formatDay } from '../format'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import Waiting from '../components/Waiting'

// Débloquer une personne qui a perdu toutes ses passkeys (ADR-0052, porteur 22/12/2026) : le
// Président ou un fondateur vérifie son identité en face à face ou en visio, puis la débloque en
// une fois. Jamais soi-même.

const METHOD: Record<string, string> = { in_person: 'En face à face', video: 'En visio' }

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'reauthentication_required')
      return "Rien n'a été enregistré : confirmez d'abord que c'est bien vous."
    if (error.code === 'accounts_unavailable')
      return 'Zitadel n’a pas tout débloqué. Rien n’est annoncé comme fait : réessayez.'
    if (error.status === 422) return 'Vérifiez les champs : la personne et ce qu’elle a perdu.'
    if (error.status === 403) return 'Cette action ne vous est pas ouverte.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; list: FactorResetList }
  | { type: 'signed-out' }
  | { type: 'forbidden' }
  | { type: 'error' }

export default function FactorResets() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    show(
      () => fetchFactorResets(controller.signal),
      (list) => setState({ type: 'ready', list }),
    ).catch((error: unknown) => {
      if (controller.signal.aborted) return
      setState(unavailable(error))
    })
    return () => controller.abort()
  }, [])

  async function unlock(person: string, reason: string, method: string): Promise<boolean> {
    setFailure(null)
    try {
      await resetFactors(person, reason, method)
      setState({ type: 'ready', list: await fetchFactorResets() })
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  return (
    <main className="page">
      <PageHeader
        title="Débloquer un compte"
        help={<Help section="reinitialisations" />}
        lead="Pour une personne qui a perdu toutes ses passkeys : vérifiez que c’est bien elle, puis débloquez-la."
        action={
          state.type === 'ready' &&
          state.list.people.length > 0 && (
            <NewItem label="Débloquer quelqu’un" testId="factor-reset-new" failure={failure}>
              {(closing) => <UnlockForm people={state.list.people} onSubmit={closing(unlock)} />}
            </NewItem>
          )
        }
      />
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && <SignedOut />}
      {state.type === 'forbidden' && <p role="alert">Cette page ne vous est pas ouverte.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && (
        <p role="alert" className="notice" data-testid="factor-reset-error">
          {failure}
        </p>
      )}
      {state.type === 'ready' && (
        <>
          {state.list.resets.length === 0 && <p>Aucun compte débloqué pour l’instant.</p>}
          {state.list.resets.length > 0 && (
            <div className="panel">
              <ul className="records" data-testid="factor-resets">
                {state.list.resets.map((line) => (
                  <li key={line.id} data-testid="factor-reset">
                    <div className="record">
                      <span className="record-main">
                        <strong>{line.person_name}</strong>
                        <span>
                          {line.reason} · {METHOD[line.method] ?? line.method}, par{' '}
                          {line.done_by_name}
                        </span>
                      </span>
                      <span className="record-date">{formatDay(line.done_at.slice(0, 10))}</span>
                      <span
                        className={`pill ${line.recovery_sent ? 'ok' : 'ko'}`}
                        data-testid="factor-reset-status"
                      >
                        {line.recovery_sent ? 'Mail envoyé' : 'Mail non envoyé'}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
    </main>
  )
}

function UnlockForm({
  people,
  onSubmit,
}: {
  people: { id: string; name: string }[]
  onSubmit: (person: string, reason: string, method: string) => unknown
}) {
  const [person, setPerson] = useState('')
  const [reason, setReason] = useState('')
  const [method, setMethod] = useState('in_person')

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void onSubmit(person, reason.trim(), method)
  }

  return (
    <form className="form" onSubmit={submit} data-testid="factor-reset-form">
      <h2>Débloquer quelqu’un</h2>
      <label>
        Personne
        <select
          value={person}
          required
          onChange={(e) => setPerson(e.target.value)}
          data-testid="factor-reset-person"
        >
          <option value="">Choisir…</option>
          {people.map((p) => (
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
      <Choice
        legend="J’ai vérifié que c’est bien elle"
        name="method"
        cards
        value={method}
        onChange={setMethod}
        options={[
          { value: 'in_person', label: 'En face à face', help: 'Je l’ai rencontrée.' },
          { value: 'video', label: 'En visio', help: 'Je l’ai vue et entendue.' },
        ]}
        testId="factor-reset-method"
      />
      <p className="hint">
        Ses sessions sont fermées et ses anciennes passkeys retirées. Elle reçoit un mail pour
        choisir un nouveau mot de passe, puis ajoute une passkey.
      </p>
      <FormFoot
        outcome="Tous les fondateurs sont prévenus."
        submit="Débloquer"
        testId="factor-reset-open"
      />
    </form>
  )
}
