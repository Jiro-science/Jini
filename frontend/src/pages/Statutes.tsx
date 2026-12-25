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
  STATUTE_GROUPS,
} from '../labels'
import CircuitActions from '../components/CircuitActions'
import { AmountField, Choice, DateField, FormFoot, Why } from '../components/Fields'
import Filters from '../components/Filters'
import Icon from '../components/Icon'
import { counted } from '../filters'
import { matches } from '../matches'
import Dialog from '../components/Dialog'
import Help from '../components/Help'
import { formatDay } from '../format'
import PageHeader from '../components/PageHeader'
import { RecordRow, RecordSheet, Row } from '../components/Records'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import Waiting from '../components/Waiting'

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
    if (error.status === 422) return 'Vérifiez les champs : valeur, décision et pourquoi.'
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
    show(
      () => fetchStatutes(controller.signal),
      (view) => setState({ type: 'ready', view }),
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
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && <SignedOut />}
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
          <Values view={state.view} failure={failure} run={run} />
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

const UNITS: Record<string, string> = { percent: '%', days: 'jours', years: 'ans' }
const NUMERIC = Object.keys(UNITS)

const KINDS = [
  { key: 'undefined', label: 'À définir', keeps: (p: StatutoryParameter) => p.value === null },
  { key: 'defined', label: 'Définis', keeps: (p: StatutoryParameter) => p.value !== null },
]
/** Un groupe ouvert montre d'abord trois paramètres : la page reste lisible. */
const FIRST = 3

function Values({ view, failure, run }: { view: StatutesView; failure: string | null; run: Run }) {
  const [search, setSearch] = useState('')
  const [only, setOnly] = useState('all')
  const [open, setOpen] = useState<string | null | undefined>(undefined)
  const [whole, setWhole] = useState<string[]>([])
  const all = view.parameters
  const defined = all.filter((p) => p.value !== null).length
  const kind = KINDS.find((k) => k.key === only)
  const known = STATUTE_GROUPS.flatMap((g) => g.keys)
  const groups = [
    ...STATUTE_GROUPS.map((g) => ({
      title: g.title,
      all: g.keys.flatMap((key) => all.filter((p) => p.key === key)),
    })),
    { title: 'Autres', all: all.filter((p) => !known.includes(p.key)) },
  ]
    .map((g) => ({
      ...g,
      found: g.all.filter(
        (p) => (!kind || kind.keeps(p)) && matches(`${statuteLabel(p.key)} ${g.title}`, search),
      ),
    }))
    .filter((g) => g.found.length > 0)
  const seeking = search.trim() !== '' || kind !== undefined
  const first = groups[0]?.title

  return (
    <section className="panel">
      <div className="progress-head">
        <h2 data-testid="parameters-defined">
          {defined} paramètre{defined > 1 ? 's' : ''} défini{defined > 1 ? 's' : ''} sur{' '}
          {all.length}
        </h2>
        {defined < all.length && (
          <small>
            Les dividendes et certaines cessions restent bloqués tant que leurs paramètres ne sont
            pas définis.
          </small>
        )}
      </div>
      <div className="gauge" aria-hidden="true">
        <i style={{ width: `${(defined / Math.max(all.length, 1)) * 100}%` }} />
      </div>
      <Filters
        search={search}
        onSearch={setSearch}
        placeholder="Chercher un paramètre"
        choices={counted(all, 'Tous', KINDS)}
        value={kind?.key ?? 'all'}
        onChoose={setOnly}
        label="Filtrer les paramètres"
        testId="parameter-filters"
      />
      {groups.length === 0 && <p role="status">Aucun paramètre à ce nom.</p>}
      <div data-testid="parameters">
        {groups.map((g) => {
          // Une recherche ouvre tout ; sinon, un groupe à la fois, le premier d'office.
          const shown = seeking || (open === undefined ? g.title === first : open === g.title)
          const long = !seeking && !whole.includes(g.title) && g.found.length > FIRST + 1
          return (
            <section key={g.title} className="fold" data-testid="parameter-group">
              <button
                type="button"
                className="fold-head"
                aria-expanded={shown}
                onClick={() => setOpen(shown ? null : g.title)}
              >
                <Icon name="chevron" />
                <strong>{g.title}</strong>
                <small>
                  {g.all.filter((p) => p.value !== null).length} sur {g.all.length} définis
                </small>
              </button>
              {shown && (
                <ul className="records">
                  {(long ? g.found.slice(0, FIRST) : g.found).map((parameter) => (
                    <Parameter
                      key={parameter.key}
                      parameter={parameter}
                      view={view}
                      failure={failure}
                      run={run}
                    />
                  ))}
                </ul>
              )}
              {shown && long && (
                <button
                  type="button"
                  className="fold-more"
                  onClick={() => setWhole([...whole, g.title])}
                  data-testid="parameter-more"
                >
                  Voir les {g.found.length - FIRST} autres paramètres de ce groupe
                </button>
              )}
            </section>
          )
        })}
      </div>
    </section>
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
      proposeStatutoryChange({
        key: parameter.key,
        value: NUMERIC.includes(parameter.kind)
          ? value.replace(/\s/g, '').replace(',', '.')
          : value,
        decision_id: decision,
        rationale,
      }),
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
            <span>Proposé au départ : {formatValue(parameter, parameter.suggestion)}</span>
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
            <ValueInput parameter={parameter} value={value} onChange={setValue} />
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
            <Why
              placeholder="Ex. : article 32 des statuts"
              value={rationale}
              onChange={setRationale}
            />
            <FormFoot
              outcome="Elle sera en vigueur après la validation du Président et le délai d'opposition des fondateurs."
              submit="Proposer cette valeur"
              testId="parameter-submit"
            />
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
      <Choice
        legend="Valeur"
        name="value"
        value={value}
        onChange={onChange}
        options={parameter.choices.map((choice) => ({ value: choice, label: choiceLabel(choice) }))}
      />
    )
  if (parameter.kind === 'date')
    return (
      <DateField label="Valeur" name="value" required value={value} onChange={onChange} first />
    )
  if (NUMERIC.includes(parameter.kind))
    return (
      <AmountField
        label="Valeur"
        name="value"
        unit={UNITS[parameter.kind]}
        price
        value={value}
        onChange={onChange}
      />
    )
  return (
    <label className="lead-field">
      Valeur
      <input
        name="value"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        required
        data-first
      />
    </label>
  )
}
