import { useEffect, useState, type FormEvent } from 'react'

import { ApiError, changeCircuit, fetchCircuits, type CircuitItem, type CircuitList } from '../api'
import { CIRCUIT_LABELS } from '../labels'
import Dialog from './Dialog'
import { Row } from './Records'

// Circuits de validation réglables (porteur, 18/11/2026) : pour chaque étape, qui valide (rôles
// par ordre de recours) et combien de personnes. Par défaut, les circuits de la SPEC ; seul le
// Président change, avec un pourquoi. Ce qui ne se règle pas : personne ne valide sa propre
// opération ; personne d'éligible → blocage et alerte.

type StepDraft = { pools: string[]; count: number; above_threshold: boolean }

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'circuit_invalid')
      return 'Circuit impossible : chaque étape a au moins un rôle, de 1 à 3 personnes.'
    if (error.status === 403) return 'Seul le Président change un circuit (connexion récente).'
    if (error.status === 422) return 'Indiquez un pourquoi.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

function describe(step: StepDraft): string {
  const who = step.pools.map((p) => CIRCUIT_LABELS[p] ?? p).join(', sinon ')
  const many = step.count > 1 ? `${step.count} personnes : ` : ''
  return `${many}${who}${step.above_threshold ? ' (au-dessus du seuil)' : ''}`
}

export default function Circuits({ canManage }: { canManage: boolean }) {
  const [list, setList] = useState<CircuitList | null>(null)
  const [failure, setFailure] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    fetchCircuits(controller.signal)
      .then(setList)
      .catch(() => undefined)
    return () => controller.abort()
  }, [])

  if (!list) return null

  async function save(body: Record<string, unknown>): Promise<boolean> {
    setFailure(null)
    try {
      await changeCircuit(body)
      setList(await fetchCircuits())
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  return (
    <section className="panel" data-testid="circuits">
      <h2>Qui valide quoi</h2>
      <p>Personne ne valide sa propre opération. Si personne ne peut valider, une alerte part.</p>
      {failure && (
        <p role="alert" className="notice" data-testid="circuit-error">
          {failure}
        </p>
      )}
      <ul className="records">
        {list.circuits.map((circuit) => (
          <Circuit
            key={circuit.circuit}
            circuit={circuit}
            maxCount={list.max_count}
            maxSteps={list.max_steps}
            canManage={canManage}
            failure={failure}
            save={save}
          />
        ))}
      </ul>
    </section>
  )
}

function Circuit({
  circuit,
  maxCount,
  maxSteps,
  canManage,
  failure,
  save,
}: {
  circuit: CircuitItem
  maxCount: number
  maxSteps: number
  canManage: boolean
  failure: string | null
  save: (body: Record<string, unknown>) => Promise<boolean>
}) {
  const [open, setOpen] = useState(false)
  const [steps, setSteps] = useState<StepDraft[]>(circuit.steps)
  const [rationale, setRationale] = useState('')

  function update(index: number, change: Partial<StepDraft>) {
    setSteps(steps.map((step, i) => (i === index ? { ...step, ...change } : step)))
  }

  function togglePool(index: number, pool: string) {
    const step = steps[index]
    if (!step) return
    const pools = step.pools.includes(pool)
      ? step.pools.filter((p) => p !== pool)
      : [...step.pools, pool]
    update(index, { pools })
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (await save({ circuit: circuit.circuit, steps, rationale })) {
      setOpen(false)
      setRationale('')
    }
  }

  return (
    <li data-testid="circuit" data-circuit={circuit.circuit}>
      <Row
        editable={canManage}
        testId="circuit-edit"
        onOpen={() => {
          setSteps(circuit.steps)
          setOpen(true)
        }}
      >
        <span className="record-main">
          <strong>{CIRCUIT_LABELS[circuit.circuit] ?? circuit.circuit}</strong>
          {circuit.steps.map((step, index) => (
            <span key={index} data-testid="circuit-step">
              {index + 1}. {describe(step)}
            </span>
          ))}
        </span>
        {circuit.is_default && (
          <span className="setting-value">
            <small>circuit de départ</small>
          </span>
        )}
      </Row>
      {open && (
        <Dialog
          label={CIRCUIT_LABELS[circuit.circuit] ?? circuit.circuit}
          onClose={() => setOpen(false)}
        >
          {failure && (
            <p role="alert" className="notice">
              {failure}
            </p>
          )}
          <form className="form" onSubmit={submit} data-testid="circuit-form">
            <h2>{CIRCUIT_LABELS[circuit.circuit] ?? circuit.circuit}</h2>
            {steps.map((step, index) => (
              <fieldset key={index} className="card">
                <legend>Étape {index + 1}</legend>
                <p>
                  <small>
                    Rôles, dans l'ordre de recours (le premier qui a quelqu'un valide) :
                  </small>
                </p>
                {circuit.pools.map((pool) => (
                  <label key={pool} className="check">
                    <input
                      type="checkbox"
                      checked={step.pools.includes(pool)}
                      onChange={() => togglePool(index, pool)}
                    />{' '}
                    {CIRCUIT_LABELS[pool] ?? pool}
                    {step.pools.includes(pool) && ` (${step.pools.indexOf(pool) + 1})`}
                  </label>
                ))}
                <label>
                  Nombre de personnes
                  <select
                    value={step.count}
                    data-testid="circuit-count"
                    onChange={(e) => update(index, { count: Number(e.target.value) })}
                  >
                    {Array.from({ length: maxCount }, (_, i) => i + 1).map((n) => (
                      <option key={n} value={n}>
                        {n}
                      </option>
                    ))}
                  </select>
                </label>
                {circuit.has_threshold && index > 0 && (
                  <label className="check">
                    <input
                      type="checkbox"
                      checked={step.above_threshold}
                      onChange={(e) => update(index, { above_threshold: e.target.checked })}
                    />{' '}
                    Seulement au-dessus du seuil de double validation
                  </label>
                )}
                {steps.length > 1 && (
                  <button
                    type="button"
                    className="button secondary"
                    onClick={() => setSteps(steps.filter((_, i) => i !== index))}
                  >
                    Retirer l'étape
                  </button>
                )}
              </fieldset>
            ))}
            {steps.length < maxSteps && (
              <button
                type="button"
                className="button secondary"
                data-testid="circuit-add-step"
                onClick={() =>
                  setSteps([...steps, { pools: [], count: 1, above_threshold: false }])
                }
              >
                Ajouter une étape
              </button>
            )}
            <label>
              Pourquoi
              <input
                name="rationale"
                value={rationale}
                onChange={(e) => setRationale(e.target.value)}
                required
                minLength={3}
              />
            </label>
            <div className="actions">
              <button type="submit" className="button" data-testid="circuit-save">
                Enregistrer
              </button>
            </div>
          </form>
        </Dialog>
      )}
    </li>
  )
}
