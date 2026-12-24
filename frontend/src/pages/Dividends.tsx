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
import CircuitActions from '../components/CircuitActions'
import Help from '../components/Help'
import { formatDay, formatXaf, groupDigits } from '../format'
import { AmountField, ShortChoice } from '../components/Fields'
import Icon from '../components/Icon'
import PageHeader from '../components/PageHeader'
import { RecordRow, RecordSheet } from '../components/Records'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import Waiting from '../components/Waiting'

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
    if (error.code === 'dividend_blocked') return 'Distribution impossible : voir le calcul.'
    if (error.code === 'decision_not_effective')
      return 'Choisissez une décision effective du registre.'
    if (error.code === 'dividend_already_recorded')
      return error.reason ?? 'Cette décision a déjà sa distribution pour cet exercice.'
    if (error.status === 403) return 'Cette action ne vous revient pas (circuit de validation).'
    if (error.status === 422) return 'Vérifiez les montants : des nombres entiers en XAF.'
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
    show(
      () => fetchDividends(controller.signal),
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
        lead="Ce qui revient aux associés."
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
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && <SignedOut />}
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
          {state.view.distributions.length > 0 && (
            <Distributions view={state.view} failure={failure} run={run} />
          )}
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
          <strong>Distribution bloquée.</strong> À définir d'abord dans les paramètres statutaires :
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

/** Nouvelle distribution, ou correction liée d'une distribution en vigueur (`corrects`). */
function ProposalForm({
  view,
  corrects,
  run,
}: {
  view: DividendView
  corrects?: Distribution
  run: (action: () => Promise<unknown>) => Promise<boolean>
}) {
  const [decision, setDecision] = useState(
    corrects?.proposal?.decision_id ?? view.decisions[0]?.id ?? '',
  )
  const [year, setYear] = useState(() =>
    String(corrects?.fiscal_year ?? new Date().getFullYear() - 1),
  )
  const [profit, setProfit] = useState(corrects?.profit_xaf ?? '')
  const [retained, setRetained] = useState(corrects?.proposal?.retained_xaf ?? '0')
  const [capital, setCapital] = useState(corrects?.proposal?.share_capital_xaf ?? '')
  const [reserveBefore, setReserveBefore] = useState(
    corrects?.proposal?.reserve_before_xaf ?? view.reserve_before_xaf ?? '0',
  )
  const [allocation, setAllocation] = useState(corrects?.reserve_allocation_xaf ?? '')
  const [amount, setAmount] = useState(groupDigits(corrects?.amount_xaf ?? ''))
  const [reason, setReason] = useState('')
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
      ...(corrects && { corrects_id: corrects.id, correction_reason: reason }),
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
      <h2>{corrects ? 'Corriger la distribution' : 'Nouvelle distribution'}</h2>
      <AmountField
        label="Montant distribué voté"
        name="amount"
        value={amount}
        onChange={setAmount}
        integer
        first={true}
      />
      {corrects && (
        <label>
          Pourquoi corriger
          <input
            name="correction_reason"
            required
            minLength={3}
            maxLength={500}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
        </label>
      )}
      {view.decisions.length === 0 ? (
        <p className="notice">
          Aucune décision effective : inscrivez d'abord celle de l'assemblée.
        </p>
      ) : (
        <ShortChoice
          legend="Décision d'assemblée"
          name="decision"
          value={decision}
          onChange={setDecision}
          options={view.decisions.map((d) => ({
            value: d.id,
            label: `${d.title} (${formatDay(d.decided_on)})`,
          }))}
        />
      )}
      <div className="form-pair">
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
            value={groupDigits(profit)}
            onChange={(e) => setProfit(e.target.value)}
            required
          />
        </label>
        <label>
          Dotation votée à la réserve légale (XAF)
          <input
            name="allocation"
            inputMode="numeric"
            value={groupDigits(allocation)}
            onChange={(e) => setAllocation(e.target.value)}
            required
          />
        </label>
        <label>
          Réserve légale déjà constituée (XAF)
          <input
            name="reserve_before"
            inputMode="numeric"
            value={groupDigits(reserveBefore)}
            onChange={(e) => setReserveBefore(e.target.value)}
          />
        </label>
        <label>
          Report à nouveau et réserves distribuables (XAF)
          <input
            name="retained"
            inputMode="numeric"
            value={groupDigits(retained)}
            onChange={(e) => setRetained(e.target.value)}
          />
        </label>
        <label>
          Capital social (XAF), d'après les souscriptions
          <input
            name="share_capital"
            inputMode="numeric"
            value={groupDigits(capital)}
            onChange={(e) => setCapital(e.target.value)}
          />
        </label>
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
      <div className="form-foot">
        <p>
          <Icon name="info" />
          <span>
            {preview?.allowed
              ? corrects
                ? "La correction suit son circuit, puis remplace l'autre distribution."
                : 'La distribution suit ensuite son circuit de validation.'
              : 'Jini vérifie la réserve légale et le partage avant toute proposition.'}
          </span>
        </p>
        <div>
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
              {corrects ? 'Proposer la correction' : 'Proposer la distribution'}
            </button>
          )}
        </div>
      </div>
    </form>
  )
}

function Lines({ lines }: { lines: Distribution['lines'] }) {
  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            <th>Associé</th>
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

function Distributions({
  view,
  failure,
  run,
}: {
  view: DividendView
  failure: string | null
  run: (action: () => Promise<unknown>) => Promise<boolean>
}) {
  const items = view.distributions
  const [openId, setOpenId] = useState<string | null>(null)
  const status = (d: Distribution) => ({
    label: CIRCUIT_STATUS_LABELS[d.status] ?? d.status,
    tone: circuitTone(d.status),
  })
  const open = items.find((d) => d.id === openId)
  return (
    <div className="panel">
      <ul className="records" data-testid="distributions">
        {items.map((d) => (
          <RecordRow
            key={d.id}
            testId="distribution"
            title={`Exercice ${d.fiscal_year}`}
            note={d.decision_title}
            status={status(d)}
            amount={xaf(d.amount_xaf)}
            onOpen={() => setOpenId(d.id)}
          />
        ))}
      </ul>
      {open && (
        <RecordSheet
          key={open.id}
          testId="distribution-sheet"
          title={`Dividendes de l'exercice ${open.fiscal_year}`}
          amount={xaf(open.amount_xaf)}
          status={status(open)}
          failure={failure}
          onClose={() => setOpenId(null)}
          facts={[
            ['Décision', open.decision_title],
            ['Réserve légale', xaf(open.reserve_allocation_xaf)],
            ['Répartition', choiceLabel(open.rule)],
            ['Corrige une distribution car', open.correction_reason],
          ]}
          actions={
            open.can_validate || open.can_oppose ? (
              <CircuitActions
                canValidate={open.can_validate}
                canOppose={open.can_oppose}
                testId="distribution"
                onAct={(action, reason) => run(() => actOnDividend(open.id, action, reason))}
              />
            ) : (
              open.can_correct && (
                <NewItem label="Corriger" testId="dividend-correct" failure={failure} secondary>
                  {(closing) => <ProposalForm view={view} corrects={open} run={closing(run)} />}
                </NewItem>
              )
            )
          }
        >
          <Lines lines={open.lines} />
        </RecordSheet>
      )}
    </div>
  )
}
