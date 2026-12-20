import { useEffect, useState } from 'react'

import { fetchContributions, type Contribution, type ContributionStage } from '../api'
import { formatDay, formatMonth, formatXaf } from '../format'
import { MOVEMENT_TYPES } from '../labels'
import { personColor } from '../people-colors'
import Receipts from './Receipts'
import { RecordSheet } from './Records'

// Transparence des apports (SPEC §6.B, ADR-0021) : pour chaque phase, qui a apporté combien, quelle
// part, et la preuve de chaque versement. Un associé extérieur ne reçoit que ses propres apports.

const COUNT = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })
type Open = { stage: ContributionStage; who: Contribution }

/** `version` change après chaque geste sur le capital : la section se relit. */
export default function Contributions({ version }: { version: unknown }) {
  const [view, setView] = useState<Awaited<ReturnType<typeof fetchContributions>> | null>(null)
  const [failed, setFailed] = useState(false)
  const [open, setOpen] = useState<Open | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    fetchContributions(controller.signal)
      .then(setView)
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true)
      })
    return () => controller.abort()
  }, [version])

  if (failed) return <p role="alert">Les apports sont indisponibles.</p>
  if (!view || view.stages.length === 0) return null
  return (
    <section data-testid="contributions">
      <h2>{view.everyone ? 'Qui a apporté quoi' : 'Vos apports'}</h2>
      <p>
        {view.everyone
          ? 'Phase par phase. Cliquez sur une personne pour voir ses versements et leurs justificatifs.'
          : 'Phase par phase. Cliquez sur une ligne pour voir vos versements et leurs justificatifs.'}
      </p>
      <div className="stages">
        {view.stages.map((stage) => (
          <Stage key={stage.key} stage={stage} onOpen={(who) => setOpen({ stage, who })} />
        ))}
      </div>
      {open && <Detail {...open} onClose={() => setOpen(null)} />}
    </section>
  )
}

function proofs(who: Contribution): { label: string; tone: string } {
  const missing = who.payments.filter((p) => p.files === 0).length
  if (who.payments.length === 0) return { label: 'Rien de versé', tone: 'attente' }
  if (missing > 0) return { label: 'Justificatif manquant', tone: 'attente' }
  return { label: 'Justifié', tone: 'ok' }
}

function Stage({
  stage,
  onOpen,
}: {
  stage: ContributionStage
  onOpen: (who: Contribution) => void
}) {
  const total = Number(stage.paid_xaf ?? 0)
  return (
    <article className="panel stage" data-testid="contribution-stage">
      <header>
        <div>
          <h3>{stage.title ?? 'Hors levée'}</h3>
          <p className="discreet">
            {[formatMonth(stage.started_on.slice(0, 7)), stage.why].filter(Boolean).join('. ')}
          </p>
        </div>
        {stage.paid_xaf !== null && (
          <p className="stage-total">
            <strong>{formatXaf(total)}</strong>
            <small>versés au total</small>
          </p>
        )}
      </header>
      {total > 0 && stage.contributions.length > 1 && (
        <div className="stage-bar" aria-hidden="true">
          {stage.contributions
            .filter((c) => Number(c.paid_xaf) > 0)
            .map((c) => (
              <i
                key={c.shareholder_id}
                className={personColor(c.rank)}
                style={{ flexGrow: Number(c.paid_xaf) }}
              />
            ))}
        </div>
      )}
      <ul>
        {stage.contributions.map((c) => (
          <li key={c.shareholder_id} data-testid="contribution">
            <button type="button" className="contribution" onClick={() => onOpen(c)}>
              <i className={`swatch ${personColor(c.rank)}`} aria-hidden="true" />
              <span className="contribution-who">
                <strong>{c.name}</strong>
                <small>
                  {c.shares > 0 && `${COUNT.format(c.shares)} actions`}
                  {Number(c.remaining_xaf) > 0 && `, reste ${formatXaf(c.remaining_xaf)} à verser`}
                </small>
              </span>
              <span className="contribution-part">
                {c.percent !== null && `${Number(c.percent).toLocaleString('fr-FR')} %`}
              </span>
              <span className={`pill ${proofs(c).tone}`}>{proofs(c).label}</span>
              <span className="amount">{formatXaf(c.paid_xaf)}</span>
            </button>
          </li>
        ))}
      </ul>
    </article>
  )
}

function Detail({ stage, who, onClose }: Open & { onClose: () => void }) {
  return (
    <RecordSheet
      testId="contribution-sheet"
      title={who.name}
      amount={formatXaf(who.paid_xaf)}
      status={proofs(who)}
      failure={null}
      onClose={onClose}
      facts={[
        ['Phase', stage.title ?? 'Hors levée'],
        ['Programme', stage.program],
        ['Part des apports', who.percent && `${Number(who.percent).toLocaleString('fr-FR')} %`],
        ['Actions', who.shares > 0 && COUNT.format(who.shares)],
        ['Promis (souscrit)', Number(who.promised_xaf) > 0 && formatXaf(who.promised_xaf)],
        ['Reste à verser', Number(who.remaining_xaf) > 0 && formatXaf(who.remaining_xaf)],
      ]}
    >
      {who.payments.map((p) => (
        <section key={p.id} className="payment" data-testid="payment">
          <h3>
            {PAID[p.type] ?? MOVEMENT_TYPES[p.type]}, {formatXaf(p.amount_xaf)}
          </h3>
          <p>
            Le {formatDay(p.occurred_on)}. {p.rationale}
          </p>
          <Receipts module="capital/movements" id={p.id} count={p.files} />
        </section>
      ))}
    </RecordSheet>
  )
}

const PAID: Record<string, string> = { capital_payment: 'Versement' }
