import { useEffect, useState, type FormEvent } from 'react'

import {
  actOnStatutoryChange,
  ApiError,
  fetchStatutes,
  NotSignedInError,
  proposeStatutoryChange,
  type StatutesView,
  type StatutoryChange,
  type StatutoryParameter,
} from '../api'
import {
  choiceLabel,
  circuitTone,
  CIRCUIT_STATUS_LABELS,
  formatValue,
  statuteLabel,
} from '../labels'
import Help from '../components/Help'

// Paramètres statutaires (SPEC §7.1, circuit 5.5) : Jini applique les mécanismes, la société
// en définit les valeurs. Une valeur se propose avec la décision qui l'a adoptée (finance),
// le Président la valide, les fondateurs peuvent s'opposer pendant le délai ; elle n'est en
// vigueur qu'ensuite. Sans valeur, le mécanisme qui en dépend reste bloqué.

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'statutory_value_invalid') return 'Valeur non valable pour ce paramètre.'
    if (error.code === 'decision_not_effective')
      return 'Choisissez une décision effective du registre.'
    if (error.status === 403) return 'Cette action ne vous revient pas (circuit de validation).'
    if (error.status === 422) return 'Vérifiez les champs : valeur, décision et pourquoi.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; view: StatutesView }
  | { type: 'signed-out' }
  | { type: 'forbidden' }
  | { type: 'error' }

export default function Statutes() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    fetchStatutes(controller.signal)
      .then((view) => setState({ type: 'ready', view }))
      .catch((error: unknown) => {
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
      setState({ type: 'ready', view: await fetchStatutes() })
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  return (
    <main className="page">
      <h1>
        Paramètres statutaires <Help section="statuts" />
      </h1>
      <p className="subtitle">
        Jini applique les règles ; les valeurs sont celles que vous adoptez (statuts, pacte,
        décisions). Une valeur entre en vigueur après validation et délai d'opposition.
      </p>
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'forbidden' && (
        <p role="alert">Les paramètres statutaires ne vous sont pas ouverts.</p>
      )}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && (
        <p role="alert" className="notice" data-testid="statute-error">
          {failure}
        </p>
      )}
      {state.type === 'ready' && (
        <>
          <Pending view={state.view} run={run} />
          <h2>Valeurs</h2>
          <ul className="list" data-testid="parameters">
            {state.view.parameters.map((parameter) => (
              <Parameter key={parameter.key} parameter={parameter} view={state.view} run={run} />
            ))}
          </ul>
        </>
      )}
    </main>
  )
}

function Pending({
  view,
  run,
}: {
  view: StatutesView
  run: (action: () => Promise<unknown>) => Promise<boolean>
}) {
  const kinds = new Map(view.parameters.map((p) => [p.key, p]))
  const open = view.changes.filter((c) => c.status === 'proposed' || c.status === 'validated')
  const done = view.changes.filter((c) => c.status !== 'proposed' && c.status !== 'validated')
  return (
    <>
      {open.length > 0 && (
        <>
          <h2>En cours</h2>
          <ul className="list" data-testid="changes">
            {open.map((change) => (
              <Change key={change.id} change={change} parameter={kinds.get(change.key)} run={run} />
            ))}
          </ul>
        </>
      )}
      {done.length > 0 && (
        <details>
          <summary>Historique ({done.length})</summary>
          <ul className="list">
            {done.map((change) => (
              <Change key={change.id} change={change} parameter={kinds.get(change.key)} run={run} />
            ))}
          </ul>
        </details>
      )}
    </>
  )
}

function Change({
  change,
  parameter,
  run,
}: {
  change: StatutoryChange
  parameter: StatutoryParameter | undefined
  run: (action: () => Promise<unknown>) => Promise<boolean>
}) {
  const [asking, setAsking] = useState<'reject' | 'oppose' | null>(null)
  const [reason, setReason] = useState('')
  const value = parameter ? formatValue(parameter, change.value) : change.value
  return (
    <li data-testid="change" className={`etat-${circuitTone(change.status)}`}>
      <div>
        <strong>{statuteLabel(change.key)}</strong> : {value}
        <br />
        <small>
          <span className={`pill ${circuitTone(change.status)}`}>
            {CIRCUIT_STATUS_LABELS[change.status] ?? change.status}
          </span>{' '}
          · décision : {change.decision_title} · pourquoi : {change.rationale}
        </small>
      </div>
      {(change.can_validate || change.can_oppose) && asking === null && (
        <div className="actions">
          {change.can_validate && (
            <>
              <button
                type="button"
                className="button"
                data-testid="change-validate"
                onClick={() => void run(() => actOnStatutoryChange(change.id, 'validate'))}
              >
                Valider
              </button>
              <button
                type="button"
                className="button secondary"
                data-testid="change-reject"
                onClick={() => setAsking('reject')}
              >
                Refuser
              </button>
            </>
          )}
          {change.can_oppose && (
            <button
              type="button"
              className="button secondary"
              data-testid="change-oppose"
              onClick={() => setAsking('oppose')}
            >
              S'opposer
            </button>
          )}
        </div>
      )}
      {asking && (
        <form
          className="actions"
          onSubmit={(event) => {
            event.preventDefault()
            void run(() => actOnStatutoryChange(change.id, asking, reason)).then((ok) => {
              if (ok) setAsking(null)
            })
          }}
        >
          <input
            name="reason"
            placeholder="Motif"
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            required
            minLength={3}
          />
          <button type="submit" className="button" data-testid="change-confirm">
            Confirmer
          </button>
        </form>
      )}
    </li>
  )
}

function Parameter({
  parameter,
  view,
  run,
}: {
  parameter: StatutoryParameter
  view: StatutesView
  run: (action: () => Promise<unknown>) => Promise<boolean>
}) {
  const [open, setOpen] = useState(false)
  const [value, setValue] = useState(parameter.value ?? parameter.suggestion ?? '')
  const [decision, setDecision] = useState(view.decisions[0]?.id ?? '')
  const [rationale, setRationale] = useState('')

  async function submit(event: FormEvent) {
    event.preventDefault()
    const ok = await run(() =>
      proposeStatutoryChange({ key: parameter.key, value, decision_id: decision, rationale }),
    )
    if (ok) {
      setOpen(false)
      setRationale('')
    }
  }

  return (
    <li
      data-testid="parameter"
      data-key={parameter.key}
      className={parameter.value === null ? 'etat-attente' : 'etat-ok'}
    >
      <div>
        <strong>{statuteLabel(parameter.key)}</strong>
        <br />
        {parameter.value !== null ? (
          <span data-testid="parameter-value">{formatValue(parameter, parameter.value)}</span>
        ) : (
          <span className="pill attente" data-testid="parameter-undefined">
            À définir
          </span>
        )}
        {parameter.value === null && parameter.suggestion && (
          <small>
            {' '}
            · valeur provisoire de la SPEC : {formatValue(parameter, parameter.suggestion)}
          </small>
        )}
      </div>
      {view.can_propose && !open && (
        <button
          type="button"
          className="button secondary"
          data-testid="parameter-propose"
          onClick={() => setOpen(true)}
        >
          {parameter.value === null ? 'Définir' : 'Modifier'}
        </button>
      )}
      {open && (
        <form className="form" onSubmit={submit} data-testid="parameter-form">
          <label>
            Valeur
            <ValueInput parameter={parameter} value={value} onChange={setValue} />
          </label>
          <label>
            Décision qui l'adopte
            <select
              name="decision"
              value={decision}
              onChange={(event) => setDecision(event.target.value)}
              required
            >
              {view.decisions.length === 0 && <option value="">Aucune décision effective</option>}
              {view.decisions.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.title} ({d.decided_on})
                </option>
              ))}
            </select>
          </label>
          <label>
            Pourquoi
            <input
              name="rationale"
              value={rationale}
              onChange={(event) => setRationale(event.target.value)}
              required
              minLength={3}
            />
          </label>
          <div className="actions">
            <button type="submit" className="button" data-testid="parameter-submit">
              Proposer
            </button>
            <button type="button" className="button secondary" onClick={() => setOpen(false)}>
              Annuler
            </button>
          </div>
        </form>
      )}
    </li>
  )
}

function ValueInput({
  parameter,
  value,
  onChange,
}: {
  parameter: StatutoryParameter
  value: string
  onChange: (value: string) => void
}) {
  if (parameter.kind === 'choice')
    return (
      <select name="value" value={value} onChange={(event) => onChange(event.target.value)}>
        {!parameter.choices.includes(value) && <option value="">Choisir</option>}
        {parameter.choices.map((choice) => (
          <option key={choice} value={choice}>
            {choiceLabel(choice)}
          </option>
        ))}
      </select>
    )
  if (parameter.kind === 'date')
    return (
      <input
        name="value"
        type="date"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        required
      />
    )
  const numeric = parameter.kind !== 'text'
  return (
    <input
      name="value"
      inputMode={numeric ? 'decimal' : undefined}
      value={value}
      onChange={(event) => onChange(event.target.value)}
      required
    />
  )
}
