import { useEffect, useState, type FormEvent } from 'react'

import {
  actOnDividend,
  ApiError,
  fetchDividends,
  NotSignedInError,
  previewDividend,
  proposeDividend,
  type Distribution,
  type DividendPreview,
  type DividendView,
} from '../api'
import { choiceLabel, circuitTone, CIRCUIT_STATUS_LABELS, statuteLabel } from '../labels'
import NewItem from '../components/NewItem'
import Help from '../components/Help'
import { formatDay, formatXaf } from '../format'
import PageHeader from '../components/PageHeader'

// Dividendes (SPEC §6.B, RG-09). Rien n'est figé : taux et plafond de la réserve légale et règle
// de répartition sont des paramètres statutaires ; tant qu'ils manquent, aucune distribution.
// Dotation et montant sont ceux votés par l'assemblée ; Jini vérifie le minimum légal et le
// distribuable, puis calcule la part de chacun à la date de la décision, au franc près.

const XAF = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })

function xaf(value: string | null): string {
  return value === null ? '—' : formatXaf(value)
}

function digits(value: string): string {
  return value.replace(/[\s  ]/g, '')
}

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'dividend_blocked') return 'Distribution impossible : voir le calcul.'
    if (error.code === 'decision_not_effective')
      return 'Choisissez une décision effective du registre.'
    if (error.status === 403) return 'Cette action ne vous revient pas (circuit de validation).'
    if (error.status === 422) return 'Vérifiez les montants : des nombres entiers en XAF.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; view: DividendView }
  | { type: 'signed-out' }
  | { type: 'forbidden' }
  | { type: 'error' }

export default function Dividends() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    fetchDividends(controller.signal)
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
      setState({ type: 'ready', view: await fetchDividends() })
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  return (
    <main className="page">
      <PageHeader
        title="Dividendes"
        help={<Help section="capital" />}
        lead="Ce qui revient aux actionnaires."
        action={
          state.type === 'ready' &&
          state.view.can_propose &&
          state.view.statutes?.missing.length === 0 && (
            <NewItem label="Nouvelle distribution" testId="dividend-new" failure={failure}>
              {(closing) => <ProposalForm view={state.view} run={closing(run)} />}
            </NewItem>
          )
        }
      />
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'forbidden' && <p role="alert">Les dividendes ne vous sont pas ouverts.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && (
        <p role="alert" className="notice" data-testid="dividend-error">
          {failure}
        </p>
      )}
      {state.type === 'ready' && (
        <>
          {state.view.statutes && <Rules statutes={state.view.statutes} />}
          <h2>{state.view.detail ? 'Distributions' : 'Mes dividendes'}</h2>
          {state.view.distributions.length === 0 && <p>Aucune distribution.</p>}
          <ul className="list" data-testid="distributions">
            {state.view.distributions.map((d) => (
              <DistributionItem key={d.id} distribution={d} run={run} />
            ))}
          </ul>
        </>
      )}
    </main>
  )
}

function Rules({ statutes }: { statutes: NonNullable<DividendView['statutes']> }) {
  if (statutes.missing.length > 0)
    return (
      <div className="notice attente" role="alert" data-testid="dividend-blocked">
        <p>
          <strong>Distribution bloquée.</strong> À définir d'abord dans les paramètres statutaires :
        </p>
        <ul>
          {statutes.missing.map((key) => (
            <li key={key}>{statuteLabel(key)}</li>
          ))}
        </ul>
        <a href="/statuts">Ouvrir les paramètres statutaires</a>
      </div>
    )
  return (
    <div className="stats" data-testid="dividend-rules">
      <div className="stat">
        <span>Réserve légale</span>
        <strong>{statutes.reserve_rate} % du bénéfice</strong>
      </div>
      <div className="stat">
        <span>Plafond</span>
        <strong>{statutes.reserve_cap} % du capital</strong>
      </div>
      <div className="stat">
        <span>Répartition</span>
        <strong>{choiceLabel(statutes.rule ?? '')}</strong>
      </div>
    </div>
  )
}

function ProposalForm({
  view,
  run,
}: {
  view: DividendView
  run: (action: () => Promise<unknown>) => Promise<boolean>
}) {
  const [decision, setDecision] = useState(view.decisions[0]?.id ?? '')
  const [year, setYear] = useState(() => String(new Date().getFullYear() - 1))
  const [profit, setProfit] = useState('')
  const [retained, setRetained] = useState('0')
  const [capital, setCapital] = useState('')
  const [reserveBefore, setReserveBefore] = useState(view.reserve_before_xaf ?? '0')
  const [allocation, setAllocation] = useState('')
  const [amount, setAmount] = useState('')
  const [preview, setPreview] = useState<DividendPreview | null>(null)
  const [failure, setFailure] = useState<string | null>(null)

  function body(): Record<string, unknown> {
    return {
      decision_id: decision,
      fiscal_year: Number(year),
      profit_xaf: digits(profit),
      retained_xaf: digits(retained) || '0',
      share_capital_xaf: digits(capital) || null,
      reserve_before_xaf: digits(reserveBefore) || '0',
      reserve_allocation_xaf: digits(allocation),
      amount_xaf: digits(amount),
    }
  }

  async function compute(event: FormEvent) {
    event.preventDefault()
    setFailure(null)
    try {
      const result = await previewDividend(body())
      setPreview(result)
      if (!capital) setCapital(result.share_capital_xaf)
    } catch (error) {
      setPreview(null)
      setFailure(message(error))
    }
  }

  return (
    <form className="form" onSubmit={compute} data-testid="dividend-form">
      <h2 style={{ margin: 0 }}>Nouvelle distribution</h2>
      <label>
        Décision d'assemblée
        <select name="decision" value={decision} onChange={(e) => setDecision(e.target.value)}>
          {view.decisions.length === 0 && <option value="">Aucune décision effective</option>}
          {view.decisions.map((d) => (
            <option key={d.id} value={d.id}>
              {d.title} ({formatDay(d.decided_on)})
            </option>
          ))}
        </select>
      </label>
      <label>
        Exercice
        <input
          name="fiscal_year"
          inputMode="numeric"
          value={year}
          onChange={(e) => setYear(e.target.value)}
        />
      </label>
      <label>
        Bénéfice de l'exercice (XAF)
        <input
          name="profit"
          inputMode="numeric"
          value={profit}
          onChange={(e) => setProfit(e.target.value)}
          required
        />
      </label>
      <label>
        Report à nouveau et réserves distribuables (XAF)
        <input
          name="retained"
          inputMode="numeric"
          value={retained}
          onChange={(e) => setRetained(e.target.value)}
        />
      </label>
      <label>
        Capital social (XAF, pré-rempli d'après les souscriptions)
        <input
          name="share_capital"
          inputMode="numeric"
          value={capital}
          onChange={(e) => setCapital(e.target.value)}
        />
      </label>
      <label>
        Réserve légale déjà constituée (XAF)
        <input
          name="reserve_before"
          inputMode="numeric"
          value={reserveBefore}
          onChange={(e) => setReserveBefore(e.target.value)}
        />
      </label>
      <label>
        Dotation votée à la réserve légale (XAF)
        <input
          name="allocation"
          inputMode="numeric"
          value={allocation}
          onChange={(e) => setAllocation(e.target.value)}
          required
        />
      </label>
      <label>
        Montant distribué voté (XAF)
        <input
          name="amount"
          inputMode="numeric"
          value={amount}
          onChange={(e) => setAmount(e.target.value)}
          required
        />
      </label>
      <div className="actions">
        <button type="submit" className="button secondary" data-testid="dividend-compute">
          Calculer
        </button>
        {preview?.allowed && (
          <button
            type="button"
            className="button"
            data-testid="dividend-submit"
            onClick={() =>
              void run(() => proposeDividend(body())).then((ok) => {
                if (ok) setPreview(null)
              })
            }
          >
            Proposer la distribution
          </button>
        )}
      </div>
      {failure && <p role="alert">{failure}</p>}
      {preview && (
        <div data-testid="dividend-preview">
          <div className="stats">
            <div className="stat">
              <span>Dotation minimale</span>
              <strong>{xaf(preview.minimum_reserve_xaf)}</strong>
            </div>
            <div className="stat">
              <span>Distribuable</span>
              <strong>{xaf(preview.distributable_xaf)}</strong>
            </div>
          </div>
          {!preview.allowed && (
            <p className="notice" role="alert" data-testid="dividend-reason">
              {preview.reason}
              {preview.nearest_exact_xaf && (
                <>
                  {' '}
                  <button
                    type="button"
                    data-testid="dividend-nearest"
                    onClick={() => setAmount(preview.nearest_exact_xaf ?? '')}
                  >
                    Utiliser {xaf(preview.nearest_exact_xaf)}
                  </button>
                </>
              )}
            </p>
          )}
          {preview.lines.length > 0 && <Lines lines={preview.lines} />}
        </div>
      )}
    </form>
  )
}

function Lines({ lines }: { lines: Distribution['lines'] }) {
  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            <th>Actionnaire</th>
            <th className="number">Base</th>
            <th className="number">Part</th>
          </tr>
        </thead>
        <tbody>
          {lines.map((line) => (
            <tr key={line.shareholder_id} data-testid="dividend-line">
              <td>{line.name}</td>
              <td className="number">{XAF.format(line.weight)}</td>
              <td className="number">{xaf(line.amount_xaf)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function DistributionItem({
  distribution,
  run,
}: {
  distribution: Distribution
  run: (action: () => Promise<unknown>) => Promise<boolean>
}) {
  const [asking, setAsking] = useState<'reject' | 'oppose' | null>(null)
  const [reason, setReason] = useState('')
  return (
    <li
      data-testid="distribution"
      className={`etat-${circuitTone(distribution.status)}`}
      style={{ display: 'block' }}
    >
      <div>
        <strong>{xaf(distribution.amount_xaf)}</strong> · exercice {distribution.fiscal_year}{' '}
        <span className={`pill ${circuitTone(distribution.status)}`}>
          {CIRCUIT_STATUS_LABELS[distribution.status] ?? distribution.status}
        </span>
        <br />
        <small>
          Décision : {distribution.decision_title} · réserve légale :{' '}
          {xaf(distribution.reserve_allocation_xaf)} · {choiceLabel(distribution.rule)}
        </small>
      </div>
      <Lines lines={distribution.lines} />
      {(distribution.can_validate || distribution.can_oppose) && asking === null && (
        <div className="actions">
          {distribution.can_validate && (
            <>
              <button
                type="button"
                className="button"
                data-testid="distribution-validate"
                onClick={() => void run(() => actOnDividend(distribution.id, 'validate'))}
              >
                Valider
              </button>
              <button
                type="button"
                className="button secondary"
                onClick={() => setAsking('reject')}
              >
                Refuser
              </button>
            </>
          )}
          {distribution.can_oppose && (
            <button
              type="button"
              className="button secondary"
              data-testid="distribution-oppose"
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
            void run(() => actOnDividend(distribution.id, asking, reason)).then((ok) => {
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
          <button type="submit" className="button">
            Confirmer
          </button>
        </form>
      )}
    </li>
  )
}
