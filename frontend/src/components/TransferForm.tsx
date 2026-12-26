import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  fetchCapitalPeople,
  fetchDecisions,
  proposeMovement,
  type CapitalPerson,
  type CapitalPosition,
  type DecisionItem,
} from '../api'
import { amountOf, formatDay, formatXaf, isoToday, sharesTotal } from '../format'
import DeedButton from './DeedButton'
import { AmountField, FormFoot, Optional } from './Fields'

// Cession d'actions (SPEC §6.H) : le mouvement part au registre et suit son circuit (§5.2), puis
// Jini remplit l'acte, à faire signer par les deux parties. Le total et la part sont calculés.

const COUNT = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })
const PART = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 2 })

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'reauthentication_required')
      return "Rien n'a été enregistré : confirmez d'abord que c'est bien vous."
    if (error.code === 'transfer_needs_decision')
      return "Les statuts exigent une décision d'agrément : choisissez-la."
    if (error.code?.startsWith('movement_') && error.reason) return error.reason
    if (error.status === 422) return 'Vérifiez les champs : actions, prix, date.'
    if (error.status === 403) return 'Cette action ne vous est pas ouverte.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

export default function TransferForm({
  positions,
  canWrite,
  onDone,
}: {
  positions: CapitalPosition[]
  // Créer l'acte demande le droit d'utiliser les modèles.
  canWrite: boolean
  onDone: () => void
}) {
  const [people, setPeople] = useState<CapitalPerson[]>([])
  const [decisions, setDecisions] = useState<DecisionItem[]>([])
  const [seller, setSeller] = useState('')
  const [buyer, setBuyer] = useState('')
  const [shares, setShares] = useState('')
  const [price, setPrice] = useState('')
  const [approval, setApproval] = useState('')
  const [today] = useState(isoToday)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)
  const [movement, setMovement] = useState<string | null>(null)

  useEffect(() => {
    fetchCapitalPeople()
      .then(setPeople)
      .catch(() => undefined)
    fetchDecisions()
      .then((all) => setDecisions(all.filter((d) => d.effective)))
      .catch(() => undefined)
  }, [])

  const max = positions.find((p) => p.shareholder_id === seller)?.shares ?? 0
  const count = amountOf(shares) ?? 0
  const total = sharesTotal(count, amountOf(price) ?? 0)
  const all = positions.reduce((sum, p) => sum + p.shares, 0)
  const signers = [seller, buyer]
    .map((id) => people.find((p) => p.shareholder_id === id)?.user_id)
    .filter((id): id is string => Boolean(id))

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setFailure(null)
    try {
      const { id } = await proposeMovement({
        type: 'share_transfer',
        shareholder_id: buyer,
        from_shareholder_id: seller,
        shares: count,
        ...(price ? { unit_price: String(amountOf(price) ?? 0) } : {}),
        ...(approval ? { approval_decision_id: approval } : {}),
        currency: 'XAF',
        amount_original: String(total),
        occurred_on: today,
        rationale: `Cession de ${count} actions`,
      })
      setMovement(id)
      onDone()
    } catch (error) {
      setFailure(message(error))
    } finally {
      setBusy(false)
    }
  }

  if (movement)
    return (
      <div className="form" data-testid="transfer-done">
        <h2>La cession est inscrite</h2>
        <p>Elle suit son circuit de validation. L'acte est à faire signer par les deux parties.</p>
        {canWrite && (
          <DeedButton
            code="acte_cession"
            sourceId={movement}
            label="Créer l'acte de cession"
            signers={signers}
            auto
          />
        )}
      </div>
    )
  return (
    <form className="form" onSubmit={(e) => void submit(e)} data-testid="transfer-form">
      <h2>Céder des actions</h2>
      <AmountField
        label="Nombre d'actions"
        name="shares"
        unit={count > 1 ? 'actions' : 'action'}
        integer
        value={shares}
        onChange={setShares}
        hint={seller && `au plus ${COUNT.format(max)}`}
      />
      <label>
        Qui cède
        <select name="seller" required value={seller} onChange={(e) => setSeller(e.target.value)}>
          <option value="">Choisir…</option>
          {positions
            .filter((p) => p.shares > 0)
            .map((p) => (
              <option key={p.shareholder_id} value={p.shareholder_id}>
                {p.name} ({COUNT.format(p.shares)} actions)
              </option>
            ))}
        </select>
      </label>
      <label>
        Qui reçoit
        <select name="buyer" required value={buyer} onChange={(e) => setBuyer(e.target.value)}>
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
        Prix par action (XAF)
        <input
          name="price"
          inputMode="decimal"
          pattern="[0-9 ]+([.,][0-9]{1,2})?"
          title="Un montant, par exemple 10 000"
          required
          value={price}
          onChange={(e) => setPrice(e.target.value)}
        />
      </label>
      {count > 0 && (
        <p className="total" data-testid="transfer-total">
          Total <strong>{formatXaf(total)}</strong>, soit{' '}
          {PART.format(all ? (count / all) * 100 : 0)} % du capital
        </p>
      )}
      {decisions.length > 0 && (
        <Optional label="Ajouter la décision d'agrément" testId="transfer-approval">
          <label>
            Décision d'agrément, si les statuts la demandent
            <select name="approval" value={approval} onChange={(e) => setApproval(e.target.value)}>
              <option value="">Aucune</option>
              {decisions.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.title} ({formatDay(d.decided_on)})
                </option>
              ))}
            </select>
          </label>
        </Optional>
      )}
      {failure && <p role="alert">{failure}</p>}
      <FormFoot
        outcome="Elle suivra son circuit de validation, puis l'acte sera à signer."
        submit="Inscrire la cession"
        busy={busy}
        missing={count > max && seller !== '' && "Le cédant n'a pas autant d'actions."}
        testId="transfer-submit"
      />
    </form>
  )
}
