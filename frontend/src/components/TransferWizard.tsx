import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  fetchCapitalPeople,
  generateDocument,
  proposeMovement,
  sendSignatureRequest,
  type CapitalPerson,
  type CapitalPosition,
} from '../api'

// Cession d'actions, de bout en bout (SPEC §6.H « Cession », lot 6) : en une fois,
// 1. le mouvement est proposé au registre (circuit §5.2 : validation, délai d'opposition) ;
// 2. Jini remplit l'acte de cession (prix total calculé) ;
// 3. l'acte part à la signature du cédant et du cessionnaire.
// Cession libre aujourd'hui (porteur, 18/11/2026) : agrément, préemption ou inaliénabilité ne
// s'appliquent que si les paramètres statutaires les prévoient (le registre le vérifie).

const XAF = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'reauthentication_required')
      return 'Action sensible : reconnectez-vous avec votre passkey, puis recommencez.'
    if (error.code === 'transfer_needs_decision')
      return 'Les statuts exigent une décision d’agrément pour cette cession.'
    if (error.status === 422) return 'Vérifiez les champs : actions, prix, date.'
    if (error.status === 403) return 'Cette action ne vous est pas ouverte.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

export default function TransferWizard({
  positions,
  onDone,
}: {
  positions: CapitalPosition[]
  onDone: () => void
}) {
  const [people, setPeople] = useState<CapitalPerson[]>([])
  const [seller, setSeller] = useState('')
  const [buyer, setBuyer] = useState('')
  const [shares, setShares] = useState('')
  const [price, setPrice] = useState('')
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)
  const [done, setDone] = useState<string | null>(null)
  const [today] = useState(() => new Date().toISOString().slice(0, 10))

  useEffect(() => {
    fetchCapitalPeople()
      .then(setPeople)
      .catch(() => undefined)
  }, [])

  const holders = positions.filter((p) => p.shares > 0)
  const max = positions.find((p) => p.shareholder_id === seller)?.shares ?? 0
  const count = Number(shares) || 0
  const unit = Number(price) || 0
  // Calculs automatiques : prix total et part du capital cédée.
  const total = count * unit
  const totalShares = positions.reduce((sum, p) => sum + p.shares, 0)
  const part = totalShares ? (count / totalShares) * 100 : 0
  const userOf = (shareholderId: string) =>
    people.find((p) => p.shareholder_id === shareholderId)?.user_id

  async function submit(event: FormEvent) {
    event.preventDefault()
    setFailure(null)
    setDone(null)
    if (count <= 0 || count > max || seller === buyer) return
    setBusy(true)
    try {
      const movement = await proposeMovement({
        type: 'share_transfer',
        shareholder_id: buyer,
        from_shareholder_id: seller,
        shares: count,
        unit_price: unit ? String(unit) : undefined,
        currency: 'XAF',
        amount_original: String(total),
        occurred_on: today,
        rationale: `Cession de ${count} actions`,
      })
      const act = await generateDocument('share_transfer_act', movement.id)
      const signers = [userOf(seller), userOf(buyer)]
        .filter((id): id is string => Boolean(id))
        .map((user_id) => ({ user_id }))
      if (signers.length) {
        await sendSignatureRequest({
          title: `Acte de cession de ${count} actions`,
          file_id: act.file_id,
          sequential: false,
          expires_at: new Date(Date.now() + 14 * 86_400_000).toISOString(),
          signers,
        })
      }
      setDone(
        signers.length === 2
          ? 'Cession proposée au registre ; l’acte est parti à la signature des deux parties.'
          : 'Cession proposée et acte généré ; une partie n’a pas de compte : envoyez l’acte depuis « Signatures ».',
      )
      setShares('')
      onDone()
    } catch (error) {
      setFailure(message(error))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="card form" onSubmit={(e) => void submit(e)} data-testid="transfer-wizard">
      <h2>Céder des actions</h2>
      <label>
        Cédant
        <select value={seller} required onChange={(e) => setSeller(e.target.value)}>
          <option value="">Choisir…</option>
          {holders.map((p) => (
            <option key={p.shareholder_id} value={p.shareholder_id}>
              {p.name} ({XAF.format(p.shares)} actions)
            </option>
          ))}
        </select>
      </label>
      <label>
        Cessionnaire
        <select value={buyer} required onChange={(e) => setBuyer(e.target.value)}>
          <option value="">Choisir…</option>
          {people
            .filter((p) => p.shareholder_id && p.shareholder_id !== seller)
            .map((p) => (
              <option key={p.shareholder_id} value={p.shareholder_id ?? ''}>
                {p.name}
              </option>
            ))}
        </select>
      </label>
      <label>
        Nombre d’actions {seller && <small>(au plus {XAF.format(max)})</small>}
        <input
          type="number"
          min={1}
          max={max || undefined}
          required
          value={shares}
          data-testid="transfer-shares"
          onChange={(e) => setShares(e.target.value)}
        />
      </label>
      <label>
        Prix par action (FCFA)
        <input
          type="number"
          min={0}
          value={price}
          data-testid="transfer-price"
          onChange={(e) => setPrice(e.target.value)}
        />
      </label>
      {count > 0 && (
        <p className="stat" data-testid="transfer-total">
          Total : <strong>{XAF.format(total)} FCFA</strong> · {part.toFixed(2)} % du capital
        </p>
      )}
      {count > max && seller && <p role="alert">Le cédant n’a que {XAF.format(max)} actions.</p>}
      <button type="submit" className="button" disabled={busy || count > max}>
        Proposer la cession et faire signer l’acte
      </button>
      {failure && <p role="alert">{failure}</p>}
      {done && <p className="notice">{done}</p>}
    </form>
  )
}
