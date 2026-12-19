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
import CircuitActions from '../components/CircuitActions'
import Dialog from '../components/Dialog'
import Help from '../components/Help'
import { formatDay } from '../format'
import PageHeader from '../components/PageHeader'
import { RecordRow, RecordSheet, Row } from '../components/Records'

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
      <PageHeader
        title="Paramètres statutaires"
        help={<Help section="statuts" />}
        lead="Les règles adoptées dans vos statuts, votre pacte et vos décisions."
      />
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
          <Pending view={state.view} failure={failure} run={run} />
          <div className="panel">
            <h2>Valeurs</h2>
            <ul className="records" data-testid="parameters">
              {state.view.parameters.map((parameter) => (
                <Parameter
                  key={parameter.key}
                  parameter={parameter}
                  view={state.view}
                  failure={failure}
                  run={run}
                />
              ))}
            </ul>
          </div>
        </>
      )}
    </main>
  )
}

type Run = (action: () => Promise<unknown>) => Promise<boolean>

function Pending({ view, failure, run }: { view: StatutesView; failure: string | null; run: Run }) {
  const [openId, setOpenId] = useState<string | null>(null)
  const kinds = new Map(view.parameters.map((p) => [p.key, p]))
  const shown = (change: StatutoryChange) => {
    const parameter = kinds.get(change.key)
    return parameter ? formatValue(parameter, change.value) : change.value
  }
  const status = (change: StatutoryChange) => ({
    label: CIRCUIT_STATUS_LABELS[change.status] ?? change.status,
    tone: circuitTone(change.status),
  })
  const current = (c: StatutoryChange) => c.status === 'proposed' || c.status === 'validated'
  const waiting = view.changes.filter(current)
  const past = view.changes.filter((c) => !current(c))
  const open = view.changes.find((c) => c.id === openId)
  const rows = (changes: StatutoryChange[]) =>
    changes.map((change) => (
      <RecordRow
        key={change.id}
        testId="change"
        title={statuteLabel(change.key)}
        note={shown(change)}
        status={status(change)}
        onOpen={() => setOpenId(change.id)}
      />
    ))
  return (
    <>
      {waiting.length > 0 && (
        <div className="panel">
          <h2>En cours</h2>
          <ul className="records" data-testid="changes">
            {rows(waiting)}
          </ul>
        </div>
      )}
      {past.length > 0 && (
        <details className="past">
          <summary>Changements passés ({past.length})</summary>
          <div className="panel">
            <ul className="records">{rows(past)}</ul>
          </div>
        </details>
      )}
      {open && (
        <RecordSheet
          key={open.id}
          testId="change-sheet"
          title={statuteLabel(open.key)}
          amount={shown(open)}
          status={status(open)}
          failure={failure}
          onClose={() => setOpenId(null)}
          facts={[
            ['Décision', open.decision_title],
            ['Pourquoi', open.rationale],
          ]}
          actions={
            (open.can_validate || open.can_oppose) && (
              <CircuitActions
                canValidate={open.can_validate}
                canOppose={open.can_oppose}
                testId="change"
                onAct={(action, reason) => run(() => actOnStatutoryChange(open.id, action, reason))}
              />
            )
          }
        />
      )}
    </>
  )
}

function Parameter({
  parameter,
  view,
  failure,
  run,
}: {
  parameter: StatutoryParameter
  view: StatutesView
  failure: string | null
  run: Run
}) {
  const [open, setOpen] = useState(false)
  const [value, setValue] = useState(parameter.value ?? parameter.suggestion ?? '')
  const [decision, setDecision] = useState(view.decisions[0]?.id ?? '')
  const [rationale, setRationale] = useState('')
  const label = statuteLabel(parameter.key)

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
    <li data-testid="parameter" data-key={parameter.key}>
      <Row editable={view.can_propose} onOpen={() => setOpen(true)} testId="parameter-propose">
        <span className="record-main">
          <strong>{label}</strong>
          {parameter.value === null && parameter.suggestion && (
            <span>Proposé au départ : {formatValue(parameter, parameter.suggestion)}</span>
          )}
        </span>
        {parameter.value !== null ? (
          <span className="setting-value">
            <strong data-testid="parameter-value">{formatValue(parameter, parameter.value)}</strong>
          </span>
        ) : (
          <span className="pill attente" data-testid="parameter-undefined">
            À définir
          </span>
        )}
      </Row>
      {open && (
        <Dialog label={label} onClose={() => setOpen(false)}>
          {failure && (
            <p role="alert" className="notice">
              {failure}
            </p>
          )}
          <form className="form" onSubmit={submit} data-testid="parameter-form">
            <h2>{label}</h2>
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
                    {d.title} ({formatDay(d.decided_on)})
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
            <button type="submit" className="button" data-testid="parameter-submit">
              Proposer
            </button>
          </form>
        </Dialog>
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
