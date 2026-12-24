import { useEffect, useState } from 'react'

import { ApiError, fetchSheet, NotSignedInError, type ShareholderSheet } from '../api'
import Help from '../components/Help'
import KeyFigure from '../components/KeyFigure'
import { formatDay, formatXaf } from '../format'
import PageHeader from '../components/PageHeader'
import { RecordRow, RecordSheet } from '../components/Records'
import { circuitTone, MOVEMENT_STATUS, MOVEMENT_TYPES } from '../labels'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import Waiting from '../components/Waiting'

// Fiche par associé (SPEC §6.B, D41) : capital souscrit, libéré, reste à libérer avec
// échéance, part actuelle, mouvements, programmes financés et prêts. Sa propre fiche par
// défaut ; celle d'un autre (`?id=`) seulement pour qui voit tout le capital.

const COUNT = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })
const PERCENT = new Intl.NumberFormat('fr-FR', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})

type State =
  | { type: 'loading' }
  | { type: 'ready'; sheet: ShareholderSheet }
  | { type: 'signed-out' }
  | { type: 'missing' }
  | { type: 'forbidden' }
  | { type: 'error' }

export default function Sheet() {
  const [state, setState] = useState<State>({ type: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    const id = new URLSearchParams(window.location.search).get('id')
    show(
      () => fetchSheet(id, controller.signal),
      (sheet) => setState({ type: 'ready', sheet }),
    ).catch((error: unknown) => {
      if (controller.signal.aborted) return
      if (error instanceof NotSignedInError) setState({ type: 'signed-out' })
      else if (error instanceof ApiError && error.status === 404) setState({ type: 'missing' })
      else if (error instanceof ApiError && error.status === 403) setState({ type: 'forbidden' })
      else setState({ type: 'error' })
    })
    return () => controller.abort()
  }, [])

  return (
    <main className="page">
      <PageHeader
        title={
          state.type === 'ready' && !state.sheet.mine ? state.sheet.name : 'Ma fiche d’associé'
        }
        help={<Help section="capital" />}
        lead={
          state.type === 'ready'
            ? `${state.sheet.kind === 'founder' ? 'Fondateur' : 'Associé'}, ${PERCENT.format(Number(state.sheet.percent))} % du capital.`
            : undefined
        }
        action={
          <a className="button secondary" href="/capital">
            Voir le capital
          </a>
        }
      />
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && <SignedOut />}
      {state.type === 'missing' && (
        <p data-testid="sheet-missing">
          Vous n'avez pas d'actions. La part de chacun est dans le tableau de bord du capital.
        </p>
      )}
      {state.type === 'forbidden' && <p role="alert">Le capital ne vous est pas ouvert.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {state.type === 'ready' && <Content sheet={state.sheet} />}
    </main>
  )
}

function Content({ sheet: s }: { sheet: ShareholderSheet }) {
  const [open, setOpen] = useState<ShareholderSheet['subscriptions'][number] | null>(null)
  const status = (value: string) => ({
    label: MOVEMENT_STATUS[value] ?? value,
    tone: circuitTone(value),
  })
  const paid = Number(s.subscribed_xaf) > 0 ? Number(s.paid_xaf) / Number(s.subscribed_xaf) : null
  return (
    <div data-testid="sheet">
      <div className="key-figures">
        <KeyFigure
          icon="capital"
          tone="info"
          label="Actions"
          value={COUNT.format(s.shares)}
          note={`${PERCENT.format(Number(s.percent))} % de ${COUNT.format(s.total_shares)}`}
          testId="sheet-shares"
        />
        <KeyFigure
          icon="documents"
          tone="info"
          label="Souscrit"
          value={formatXaf(s.subscribed_xaf)}
        />
        <KeyFigure
          icon="check"
          tone="ok"
          label="Libéré"
          value={formatXaf(s.paid_xaf)}
          note={paid === null ? undefined : `${Math.round(paid * 100)} % du souscrit`}
          testId="sheet-paid"
        />
        <KeyFigure
          icon="clock"
          tone={Number(s.remaining_xaf) > 0 ? 'attente' : 'ok'}
          label="Reste à libérer"
          value={formatXaf(s.remaining_xaf)}
          note={s.next_due ? `avant le ${formatDay(s.next_due)}` : undefined}
          testId="sheet-remaining"
        />
      </div>
      {s.subscriptions.length > 0 && (
        <div className="panel">
          <h2>Souscriptions</h2>
          <ul className="records" data-testid="sheet-subscriptions">
            {s.subscriptions.map((line) => (
              <RecordRow
                key={line.id}
                testId="sheet-subscription"
                title={`${COUNT.format(line.shares)} actions`}
                note={line.funding_round}
                date={formatDay(line.occurred_on)}
                status={status(line.status)}
                amount={formatXaf(line.subscribed_xaf)}
                onOpen={() => setOpen(line)}
              />
            ))}
          </ul>
        </div>
      )}
      {(s.programs.length > 0 || s.loans.length > 0) && (
        <div className="columns">
          {s.programs.length > 0 && (
            <div className="panel">
              <h2>Programmes financés</h2>
              <ul className="lines">
                {s.programs.map((p) => (
                  <li key={p.program}>
                    <span>{p.program}</span>
                    <strong>{formatXaf(p.paid_xaf)}</strong>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {s.loans.length > 0 && (
            <div className="panel">
              <h2>Prêts à l'entreprise</h2>
              <ul className="lines">
                {s.loans.map((loan) => (
                  <li key={loan.id}>
                    <span>
                      {formatXaf(loan.amount_xaf)}, le {formatDay(loan.granted_on)}
                    </span>
                    <strong>Reste dû {formatXaf(loan.outstanding_xaf)}</strong>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
      <div className="panel">
        <h2>Mouvements</h2>
        {s.movements.length === 0 && <p>Aucun mouvement.</p>}
        <ul className="lines" data-testid="sheet-movements">
          {s.movements.map((m) => (
            <li key={m.id}>
              <span>
                {MOVEMENT_TYPES[m.type] ?? m.type}
                {m.outgoing && ' (actions cédées)'}
              </span>
              <small>{formatDay(m.occurred_on)}</small>
              <span className={`pill ${circuitTone(m.status)}`}>{status(m.status).label}</span>
              <strong>
                {m.shares > 0 ? `${COUNT.format(m.shares)} actions` : formatXaf(m.amount_xaf)}
              </strong>
            </li>
          ))}
        </ul>
      </div>
      {open && (
        <RecordSheet
          testId="subscription-sheet"
          title="Souscription"
          amount={`${COUNT.format(open.shares)} actions`}
          status={status(open.status)}
          failure={null}
          onClose={() => setOpen(null)}
          facts={[
            ['Date', formatDay(open.occurred_on)],
            ['Prix par action', open.unit_price && formatXaf(open.unit_price)],
            ['Souscrit', formatXaf(open.subscribed_xaf)],
            ['Libéré', formatXaf(open.paid_xaf)],
            ['Reste à libérer', formatXaf(open.remaining_xaf)],
            ['Échéance', open.due_date && formatDay(open.due_date)],
            ['Levée', open.funding_round],
          ]}
        />
      )}
    </div>
  )
}
