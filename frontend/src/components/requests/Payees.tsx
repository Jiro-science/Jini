import { useEffect, useState } from 'react'

import {
  archivePayee,
  fetchPayees,
  PAYEE_STATUS,
  readPayeePayout,
  requestFailure,
  verifyPayee,
  type Payee,
  type PayeePayout,
} from '../../expenseRequests'
import { show } from '../../memory'
import Dialog from '../Dialog'
import ReasonForm from '../ReasonForm'
import PayeeForm from './PayeeForm'

/** Bénéficiaires extérieurs : la finance relit les coordonnées et les vérifie avant de payer. */
export default function Payees({ onChanged }: { onChanged: () => void }) {
  const [payees, setPayees] = useState<Payee[]>([])
  const [version, setVersion] = useState(0)
  const [adding, setAdding] = useState(false)
  const [openId, setOpenId] = useState<string | null>(null)
  useEffect(() => {
    const controller = new AbortController()
    show(() => fetchPayees(controller.signal), setPayees).catch(() => undefined)
    return () => controller.abort()
  }, [version])
  const refresh = () => {
    setVersion((v) => v + 1)
    onChanged()
  }
  const waiting = payees.filter((p) => p.can_verify)
  const opened = payees.find((p) => p.id === openId)
  const rows = (list: Payee[]) => (
    <ul className="records" data-testid="payees">
      {list.map((p) => (
        <li key={p.id} data-testid="payee" data-status={p.status}>
          <button type="button" className="record" onClick={() => setOpenId(p.id)}>
            <span className="record-main">
              <strong>{p.name}</strong>
              <span>{p.kind === 'company' ? 'Société' : 'Personne'}</span>
            </span>
            <span className={`pill ${PAYEE_STATUS[p.status].tone}`}>
              {PAYEE_STATUS[p.status].label}
            </span>
          </button>
        </li>
      ))}
    </ul>
  )
  return (
    <>
      {waiting.length > 0 && (
        <section className="panel">
          <h2>Bénéficiaires à vérifier</h2>
          <p className="discreet">Relisez leurs coordonnées avant le premier paiement.</p>
          {rows(waiting)}
        </section>
      )}
      <details className="disclosure" data-testid="payees-all">
        <summary>Bénéficiaires extérieurs</summary>
        {payees.length === 0 ? <p>Aucun pour le moment.</p> : rows(payees)}
        <button
          type="button"
          className="button secondary"
          onClick={() => setAdding(true)}
          data-testid="payee-new"
        >
          Ajouter un bénéficiaire
        </button>
      </details>
      {adding && (
        <PayeeForm
          onClose={() => setAdding(false)}
          onDone={() => {
            setAdding(false)
            refresh()
          }}
        />
      )}
      {opened && (
        <PayeeSheet
          key={`${opened.id}-${opened.status}`}
          payee={opened}
          onClose={() => setOpenId(null)}
          onChanged={refresh}
        />
      )}
    </>
  )
}

/** Coordonnées complètes, à la demande : la lecture est inscrite au journal d'audit. */
export function PayeePayoutPeek({
  id,
  onRead,
}: {
  id: string
  onRead?: (payout: PayeePayout) => void
}) {
  const [found, setFound] = useState<PayeePayout | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  if (failure) return <p role="alert">{failure}</p>
  if (!found)
    return (
      <button
        type="button"
        className="button secondary"
        onClick={() =>
          void readPayeePayout(id).then(
            (payout) => {
              setFound(payout)
              onRead?.(payout)
            },
            (error: unknown) => setFailure(requestFailure(error)),
          )
        }
        data-testid="payee-payout-show"
      >
        Voir ses coordonnées de paiement
      </button>
    )
  const p = found.payout
  const facts: [string, string | null | undefined][] = p
    ? [
        ['Titulaire', p.holder],
        ['RIB', p.rib],
        [p.operator === 'moov' ? 'Moov Money' : 'Airtel Money', p.phone],
        ['Contact', found.contact],
      ]
    : [
        ['Paiement', 'Espèces ou carte : aucune coordonnée'],
        ['Contact', found.contact],
      ]
  return (
    <dl className="details" data-testid="payee-payout">
      {facts.map(
        ([label, value]) =>
          value && (
            <div key={label} className="fact">
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ),
      )}
    </dl>
  )
}

function PayeeSheet({
  payee: p,
  onClose,
  onChanged,
}: {
  payee: Payee
  onClose: () => void
  onChanged: () => void
}) {
  const [read, setRead] = useState<PayeePayout | null>(null)
  const [mode, setMode] = useState<'idle' | 'change' | 'archive'>('idle')
  const [failure, setFailure] = useState<string | null>(null)
  async function run(action: () => Promise<unknown>, done?: () => void): Promise<boolean> {
    setFailure(null)
    try {
      await action()
      onChanged()
      done?.()
      return true
    } catch (error) {
      setFailure(requestFailure(error))
      return false
    }
  }
  return (
    <>
      <Dialog label={p.name} variant="panel" onClose={onClose} testId="payee-sheet">
        <div className="sheet">
          <div className="sheet-body">
            <h2>{p.name}</h2>
            <span className={`pill ${PAYEE_STATUS[p.status].tone}`}>
              {PAYEE_STATUS[p.status].label}
            </span>
            {failure && <p role="alert">{failure}</p>}
            {p.can_archive ? (
              <PayeePayoutPeek id={p.id} onRead={setRead} />
            ) : (
              <p className="discreet">Seule la finance voit ses coordonnées de paiement.</p>
            )}
            {p.can_verify && !read && (
              <p className="discreet">Relisez-les pour pouvoir les vérifier.</p>
            )}
          </div>
          <div className="sheet-actions">
            {mode === 'archive' ? (
              <ReasonForm
                label="Pourquoi l'archiver"
                name="reason"
                submit="Archiver"
                testId="payee-archive-confirm"
                onBack={() => setMode('idle')}
                onSubmit={(reason) => run(() => archivePayee(p.id, reason), onClose)}
              />
            ) : (
              <div className="actions">
                {p.can_archive && (
                  <button
                    type="button"
                    className="button secondary"
                    onClick={() => setMode('archive')}
                    data-testid="payee-archive"
                  >
                    Archiver
                  </button>
                )}
                {p.can_change && (
                  <button
                    type="button"
                    className="button secondary"
                    onClick={() => setMode('change')}
                    data-testid="payee-change"
                  >
                    Changer ses coordonnées
                  </button>
                )}
                {p.can_verify && (
                  <button
                    type="button"
                    className="button"
                    disabled={!read}
                    onClick={() => void run(() => verifyPayee(p.id, read?.method_id ?? null))}
                    data-testid="payee-verify"
                  >
                    Coordonnées vérifiées
                  </button>
                )}
              </div>
            )}
          </div>
        </div>
      </Dialog>
      {mode === 'change' && (
        <PayeeForm
          payee={p}
          onClose={() => setMode('idle')}
          onDone={() => {
            setMode('idle')
            onChanged()
          }}
        />
      )}
    </>
  )
}
