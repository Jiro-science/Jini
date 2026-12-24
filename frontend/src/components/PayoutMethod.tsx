import { useEffect, useState, type FormEvent } from 'react'

import { Choice, FormFoot } from './Fields'
import { ApiError, fetchOwnPayout, recordOwnPayout, type OwnPayout } from '../api'
import { show } from '../memory'

// Moyen de remboursement des notes de frais (ADR-0034) : saisi par l'employé lui-même, par
// virement (RIB) ou mobile money (Airtel Money, Moov Money). L'employé n'en revoit que la fin ;
// la finance seule le voit en entier. Chaque modification exige une connexion récente et
// prévient l'employé et la finance par mail.

const OPERATOR = { airtel: 'Airtel Money', moov: 'Moov Money' } as const

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'reauthentication_required')
      return "Rien n'a été enregistré : confirmez d'abord que c'est bien vous."
    if (error.status === 422)
      return 'Vérifiez : RIB de 23 caractères, ou numéro +241 suivi de 8 ou 9 chiffres.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

export default function PayoutMethod() {
  const [current, setCurrent] = useState<OwnPayout | null>(null)
  const [editing, setEditing] = useState(false)
  const [kind, setKind] = useState<'bank' | 'mobile_money'>('mobile_money')
  const [holder, setHolder] = useState('')
  const [rib, setRib] = useState('')
  const [operator, setOperator] = useState<'airtel' | 'moov'>('airtel')
  const [phone, setPhone] = useState('')
  const [failure, setFailure] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    show(() => fetchOwnPayout(controller.signal), setCurrent).catch(() => setCurrent(null))
    return () => controller.abort()
  }, [])

  async function submit(event: FormEvent) {
    event.preventDefault()
    setFailure(null)
    try {
      const body =
        kind === 'bank' ? { kind, holder, rib } : { kind, holder, operator, phone: phone.trim() }
      setCurrent(await recordOwnPayout(body))
      setEditing(false)
      setRib('')
      setPhone('')
    } catch (error) {
      setFailure(message(error))
    }
  }

  return (
    <section className="panel" data-testid="payout-method">
      <h2>Mes remboursements</h2>
      {current ? (
        <p data-testid="payout-current">
          {current.kind === 'bank'
            ? `Virement sur le RIB se terminant par ${current.ending}`
            : `${current.operator ? OPERATOR[current.operator] : 'Mobile money'}, numéro se terminant par ${current.ending}`}{' '}
          · {current.holder}
        </p>
      ) : (
        <p data-testid="payout-none">
          Vous avancez parfois des frais ? Dites-nous où vous rembourser.
        </p>
      )}
      <p className="discreet">
        Seule la finance le voit en entier. Chaque changement vous est signalé par mail.
      </p>
      {failure && (
        <p role="alert" data-testid="payout-error">
          {failure}
        </p>
      )}
      {!editing ? (
        <button
          type="button"
          className="button secondary"
          onClick={() => setEditing(true)}
          data-testid="payout-edit"
        >
          {current ? 'Modifier' : 'Indiquer mon moyen de remboursement'}
        </button>
      ) : (
        <form onSubmit={submit} className="form">
          <Choice
            legend="Me rembourser par"
            name="kind"
            cards
            value={kind}
            onChange={(value) => setKind(value as 'bank' | 'mobile_money')}
            options={[
              { value: 'mobile_money', label: 'Mobile money', help: 'Airtel ou Moov.' },
              { value: 'bank', label: 'Virement', help: 'Sur mon RIB.' },
            ]}
          />
          <label>
            Titulaire
            <input
              required
              minLength={3}
              maxLength={140}
              value={holder}
              onChange={(e) => setHolder(e.target.value)}
              name="holder"
              autoComplete="name"
            />
          </label>
          {kind === 'bank' ? (
            <label>
              RIB (23 caractères)
              <input
                required
                maxLength={40}
                value={rib}
                onChange={(e) => setRib(e.target.value)}
                name="rib"
                autoComplete="off"
              />
            </label>
          ) : (
            <>
              <Choice
                legend="Opérateur"
                name="operator"
                value={operator}
                onChange={(value) => setOperator(value as 'airtel' | 'moov')}
                options={Object.entries(OPERATOR).map(([value, label]) => ({ value, label }))}
              />
              <label>
                Numéro
                <input
                  required
                  type="tel"
                  inputMode="tel"
                  maxLength={24}
                  placeholder="+241 …"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  name="phone"
                />
              </label>
            </>
          )}
          <FormFoot
            outcome="Vous et la finance serez prévenus par mail."
            submit="Enregistrer ce moyen"
            testId="payout-save"
          />
        </form>
      )}
    </section>
  )
}
