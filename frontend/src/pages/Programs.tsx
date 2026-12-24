import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  createProgram,
  createRound,
  fetchDecisionChoices,
  fetchPrograms,
  NotSignedInError,
  type ProgramView,
} from '../api'
import { AmountField, DateField, FormFoot, Optional, ShortChoice, Why } from '../components/Fields'
import NewItem from '../components/NewItem'
import Help from '../components/Help'
import { formatDay, formatXaf } from '../format'
import PageHeader from '../components/PageHeader'
import { RecordRow, RecordSheet } from '../components/Records'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import Waiting from '../components/Waiting'

// Programmes d'investissement et levées (SPEC §6.B) : ce que finance l'argent levé, découpé en
// phases ; chaque levée fixe son prix par une décision effective (prix « tous », et prix
// « fondateurs » s'il y a lieu, RG-08). L'argent levé par programme vient des libérations
// effectives des souscriptions rattachées.

function xaf(value: string): string {
  return formatXaf(value)
}

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'decision_not_effective')
      return 'La décision doit être effective : inscrite ou confirmée par le Président.'
    if (error.code === 'phase_not_found') return 'Cette phase n’appartient pas au programme.'
    if (error.status === 403) return 'Seuls la finance et le Président créent programmes et levées.'
    if (error.status === 422) return 'Vérifiez les champs : un nom, un prix ou un pourquoi manque.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; view: ProgramView }
  | { type: 'signed-out' }
  | { type: 'forbidden' }
  | { type: 'error' }

export default function Programs() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)
  const [openId, setOpenId] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    show(
      () => fetchPrograms(controller.signal),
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
      setState({ type: 'ready', view: await fetchPrograms() })
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  return (
    <main className="page">
      <PageHeader
        title="Programmes et levées"
        lead="Ce que l'argent des associés finance."
        help={<Help section="capital" />}
        action={
          <div className="actions">
            {state.type === 'ready' && state.view.can_manage && (
              <NewItem label="Nouvelle levée" testId="round-new" failure={failure} secondary>
                {(closing) => (
                  <RoundForm
                    view={state.view}
                    onSubmit={closing((body: Record<string, unknown>) =>
                      run(() => createRound(body)),
                    )}
                  />
                )}
              </NewItem>
            )}
            {state.type === 'ready' && state.view.can_manage && (
              <NewItem label="Nouveau programme" testId="program-new" failure={failure}>
                {(closing) => (
                  <ProgramForm
                    onSubmit={closing((body: Record<string, unknown>) =>
                      run(() => createProgram(body)),
                    )}
                  />
                )}
              </NewItem>
            )}
          </div>
        }
      />
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && <SignedOut />}
      {state.type === 'forbidden' && <p role="alert">Le capital ne vous est pas ouvert.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && (
        <p role="alert" data-testid="program-error">
          {failure}
        </p>
      )}
      {state.type === 'ready' && (
        <>
          <h2>Programmes</h2>
          {state.view.programs.length === 0 && <p>Aucun programme pour l'instant.</p>}
          {state.view.programs.length > 0 && (
            <div className="panel">
              <ul className="records" data-testid="programs">
                {state.view.programs.map((p) => (
                  <RecordRow
                    key={p.id}
                    testId="program"
                    title={p.name}
                    note={p.rationale}
                    status={{
                      label: p.phases.length > 1 ? `${p.phases.length} phases` : 'Une phase',
                    }}
                    amount={xaf(p.raised_xaf)}
                    onOpen={() => setOpenId(p.id)}
                  />
                ))}
              </ul>
            </div>
          )}
          {state.view.programs
            .filter((p) => p.id === openId)
            .map((p) => (
              <RecordSheet
                key={p.id}
                testId="program-sheet"
                title={p.name}
                amount={xaf(p.raised_xaf)}
                status={{ label: 'Déjà levé', tone: 'ok' }}
                failure={null}
                onClose={() => setOpenId(null)}
                facts={[
                  ['Pourquoi', p.rationale],
                  ...p.phases.map((f): [string, string] => [f.name, f.rationale]),
                ]}
              />
            ))}
          <h2>Levées</h2>
          {state.view.rounds.length === 0 && <p>Aucune levée pour l'instant.</p>}
          {state.view.rounds.length > 0 && (
            <div className="panel">
              <ul className="records" data-testid="rounds">
                {state.view.rounds.map((r) => (
                  <RecordRow
                    key={r.id}
                    testId="round"
                    title={r.name}
                    note={state.view.programs.find((p) => p.id === r.program_id)?.name}
                    date={formatDay(r.opened_on)}
                    status={{ label: "Prix d'une action" }}
                    amount={xaf(r.reference_price)}
                    onOpen={() => setOpenId(r.id)}
                  />
                ))}
              </ul>
            </div>
          )}
          {state.view.rounds
            .filter((r) => r.id === openId)
            .map((r) => {
              const program = state.view.programs.find((p) => p.id === r.program_id)
              return (
                <RecordSheet
                  key={r.id}
                  testId="round-sheet"
                  title={r.name}
                  amount={xaf(r.reference_price)}
                  status={{ label: "Prix d'une action" }}
                  failure={null}
                  onClose={() => setOpenId(null)}
                  facts={[
                    ['Décision', r.decision_title],
                    ['Ouverte le', formatDay(r.opened_on)],
                    ['Programme', program?.name],
                    ['Phase', program?.phases.find((f) => f.id === r.phase_id)?.name],
                    ['Prix des fondateurs', r.founder_price && xaf(r.founder_price)],
                    ['Valorisation', r.valuation_xaf && xaf(r.valuation_xaf)],
                  ]}
                />
              )
            })}
        </>
      )}
    </main>
  )
}

function ProgramForm({
  onSubmit,
}: {
  onSubmit: (body: Record<string, unknown>) => Promise<boolean>
}) {
  const [name, setName] = useState('')
  const [rationale, setRationale] = useState('')
  const [phases, setPhases] = useState('')

  async function submit(event: FormEvent) {
    event.preventDefault()
    const list = phases
      .split('\n')
      .map((line) => line.trim())
      .filter(Boolean)
      .map((line) => {
        const [phase, ...why] = line.split(':')
        return { name: (phase ?? '').trim(), rationale: why.join(':').trim() || rationale }
      })
    const ok = await onSubmit({ name, rationale, phases: list })
    if (ok) {
      setName('')
      setRationale('')
      setPhases('')
    }
  }

  return (
    <form className="form" onSubmit={(e) => void submit(e)} data-testid="program-form">
      <h2>Nouveau programme</h2>
      <label className="lead-field">
        Nom
        <input
          required
          minLength={3}
          maxLength={120}
          value={name}
          onChange={(e) => setName(e.target.value)}
          name="program_name"
          placeholder="Ex. : Ouverture de Port-Gentil"
          data-first
        />
      </label>
      <Why name="program_rationale" value={rationale} onChange={setRationale} />
      <Optional label="Découper en phases" testId="program-phases">
        <label>
          Phases, une par ligne (« Phase 1 : pourquoi »)
          <textarea
            rows={3}
            value={phases}
            onChange={(e) => setPhases(e.target.value)}
            name="phases"
          />
        </label>
      </Optional>
      <FormFoot
        outcome="Une levée pourra ensuite financer ce programme."
        submit="Créer le programme"
        testId="program-submit"
      />
    </form>
  )
}

function RoundForm({
  view,
  onSubmit,
}: {
  view: ProgramView
  onSubmit: (body: Record<string, unknown>) => Promise<boolean>
}) {
  const [decisions, setDecisions] = useState<{ id: string; title: string }[]>([])
  const initial = () => ({
    name: '',
    decision_id: '',
    program_id: '',
    phase_id: '',
    reference_price: '',
    founder_price: '',
    valuation_xaf: '',
    opened_on: '',
    rationale: '',
  })
  const [form, setForm] = useState(initial)
  const set = (key: keyof ReturnType<typeof initial>) => (value: string) =>
    setForm({ ...form, [key]: value })

  useEffect(() => {
    fetchDecisionChoices()
      .then((all) => setDecisions(all.filter((d) => d.effective)))
      .catch(() => setDecisions([]))
  }, [])

  const program = view.programs.find((p) => p.id === form.program_id)
  const clean = (value: string) => value.replace(/\s/g, '').replace(',', '.') || null

  async function submit(event: FormEvent) {
    event.preventDefault()
    const ok = await onSubmit({
      name: form.name,
      decision_id: form.decision_id,
      program_id: form.program_id || null,
      phase_id: form.phase_id || null,
      reference_price: clean(form.reference_price),
      founder_price: clean(form.founder_price),
      valuation_xaf: clean(form.valuation_xaf),
      opened_on: form.opened_on,
      rationale: form.rationale,
    })
    if (ok) setForm(initial())
  }

  return (
    <form className="form" onSubmit={(e) => void submit(e)} data-testid="round-form">
      <h2>Nouvelle levée</h2>
      <AmountField
        label="Prix de l'action, pour tous"
        name="reference_price"
        value={form.reference_price}
        onChange={set('reference_price')}
      />
      <label>
        Nom
        <input
          required
          minLength={3}
          maxLength={120}
          value={form.name}
          onChange={(e) => set('name')(e.target.value)}
          name="round_name"
          placeholder="Ex. : Levée de 2027"
        />
      </label>
      <label>
        Décision effective qui fixe le prix
        <select
          required
          value={form.decision_id}
          onChange={(e) => set('decision_id')(e.target.value)}
          name="decision_id"
        >
          <option value="">Choisir…</option>
          {decisions.map((d) => (
            <option key={d.id} value={d.id}>
              {d.title}
            </option>
          ))}
        </select>
      </label>
      <DateField
        label="Ouverte le"
        name="opened_on"
        value={form.opened_on}
        onChange={set('opened_on')}
        required
      />
      <Why name="round_rationale" value={form.rationale} onChange={set('rationale')} />
      {view.programs.length > 0 && (
        <Optional label="Rattacher à un programme" testId="round-program">
          <ShortChoice
            legend="Programme financé"
            name="program_id"
            value={form.program_id}
            onChange={(id) => setForm({ ...form, program_id: id, phase_id: '' })}
            options={[
              { value: '', label: 'Aucun' },
              ...view.programs.map((p) => ({ value: p.id, label: p.name })),
            ]}
          />
          {program && program.phases.length > 0 && (
            <ShortChoice
              legend="Phase"
              name="phase_id"
              value={form.phase_id}
              onChange={set('phase_id')}
              options={[
                { value: '', label: 'Toutes' },
                ...program.phases.map((f) => ({ value: f.id, label: f.name })),
              ]}
            />
          )}
        </Optional>
      )}
      <Optional label="Ajouter un prix pour les fondateurs" testId="round-founders">
        <label>
          Prix pour les fondateurs (XAF)
          <input
            inputMode="decimal"
            value={form.founder_price}
            onChange={(e) => set('founder_price')(e.target.value)}
            name="founder_price"
          />
        </label>
      </Optional>
      <Optional label="Ajouter la valorisation de l'entreprise" testId="round-valuation">
        <label>
          Valorisation de l'entreprise (XAF)
          <input
            inputMode="numeric"
            value={form.valuation_xaf}
            onChange={(e) => set('valuation_xaf')(e.target.value)}
            name="valuation_xaf"
          />
        </label>
      </Optional>
      <FormFoot
        outcome="Les souscriptions rattachées à la levée suivent leur propre circuit."
        submit="Créer la levée"
        testId="round-submit"
      />
    </form>
  )
}
