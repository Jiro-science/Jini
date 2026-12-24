import { useEffect, useState } from 'react'

import { fetchMyPayslips, NotSignedInError, payslipLink, type PayslipItem } from '../api'
import Help from '../components/Help'
import PageHeader from '../components/PageHeader'
import { RecordRow } from '../components/Records'
import { formatDay, formatMonth } from '../format'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import Waiting from '../components/Waiting'

// Mes fiches de paie (SPEC §6.J, RG-25) : les siennes seulement. Un clic ouvre le PDF par un
// lien à usage unique ; une fiche rectifiée reste visible à côté de la bonne.

type State =
  | { type: 'loading' }
  | { type: 'ready'; payslips: PayslipItem[] }
  | { type: 'signed-out' }
  | { type: 'error' }

export default function MyPayslips() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    show(
      () => fetchMyPayslips(controller.signal),
      (payslips) => setState({ type: 'ready', payslips }),
    ).catch((error: unknown) => {
      if (controller.signal.aborted) return
      setState(error instanceof NotSignedInError ? { type: 'signed-out' } : { type: 'error' })
    })
    return () => controller.abort()
  }, [])

  async function open(id: string) {
    setFailed(false)
    try {
      window.open(await payslipLink(id), '_blank', 'noopener')
    } catch {
      setFailed(true)
    }
  }

  // La plus récente de chaque mois est la bonne ; les autres ont été corrigées.
  const current = new Set<string>()
  const latest = new Set<string>()
  if (state.type === 'ready')
    for (const p of state.payslips)
      if (!current.has(p.period)) {
        current.add(p.period)
        latest.add(p.id)
      }

  return (
    <main className="page">
      <PageHeader
        title="Mes fiches de paie"
        help={<Help section="fiches-de-paie" />}
        lead="Seuls vous, le Président et la finance peuvent les ouvrir."
      />
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && <SignedOut />}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failed && (
        <p role="alert" className="notice">
          La fiche ne s'ouvre pas. Réessayez dans un instant.
        </p>
      )}
      {state.type === 'ready' && state.payslips.length === 0 && (
        <p>Aucune fiche pour l'instant. Un mail vous préviendra à la première.</p>
      )}
      {state.type === 'ready' && state.payslips.length > 0 && (
        <div className="panel">
          <ul className="records" data-testid="my-payslips">
            {state.payslips.map((p) => (
              <RecordRow
                key={p.id}
                testId="my-payslip"
                title={formatMonth(p.period)}
                note={p.rationale ? `Corrigée : ${p.rationale}` : null}
                date={`Reçue le ${formatDay(p.created_at)}`}
                status={
                  latest.has(p.id) ? { label: 'Ouvrir le PDF', tone: 'ok' } : { label: 'Remplacée' }
                }
                onOpen={() => void open(p.id)}
              />
            ))}
          </ul>
        </div>
      )}
    </main>
  )
}
