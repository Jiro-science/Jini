import { useState, type FormEvent } from 'react'

import Dialog from '../Dialog'
import { Choice, FormFoot } from '../Fields'
import { changePayee, createPayee, requestFailure, type Payee } from '../../expenseRequests'

/** Un bénéficiaire extérieur, ou de nouvelles coordonnées pour lui. Elles ne se relisent plus
 * ensuite que par la finance, qui les vérifie avant le premier paiement. */
export default function PayeeForm({
  payee,
  onClose,
  onDone,
}: {
  /** Donné : on change seulement ses coordonnées. */
  payee?: Payee
  onClose: () => void
  onDone: (payee?: Payee) => void
}) {
  const [kind, setKind] = useState('company')
  const [means, setMeans] = useState('mobile_money')
  const [operator, setOperator] = useState('airtel')
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const field = (name: string) => String(new FormData(event.currentTarget).get(name) ?? '').trim()
    const payout =
      means === 'none'
        ? null
        : means === 'bank'
          ? { kind: means, holder: field('holder'), rib: field('rib') }
          : { kind: means, holder: field('holder'), operator, phone: field('phone') }
    const created = { name: field('name'), kind, contact: field('contact') || null, payout }
    setBusy(true)
    setFailure(null)
    try {
      if (payee) {
        await changePayee(payee.id, payout ?? {})
        onDone()
      } else onDone(await createPayee(created))
    } catch (error) {
      const known = requestFailure(error)
      setFailure(
        known.startsWith('Vérifiez les champs')
          ? 'Vérifiez : RIB de 23 caractères, ou numéro +241 suivi de 8 ou 9 chiffres.'
          : known,
      )
    } finally {
      setBusy(false)
    }
  }

  const title = payee ? `Nouvelles coordonnées de ${payee.name}` : 'Nouveau bénéficiaire'
  return (
    <Dialog label={title} onClose={onClose}>
      {failure && (
        <p role="alert" className="notice">
          {failure}
        </p>
      )}
      <form className="form" onSubmit={(event) => void submit(event)} data-testid="payee-form">
        <h2>{title}</h2>
        {!payee && (
          <>
            <Choice
              legend="C'est"
              name="kind"
              value={kind}
              onChange={setKind}
              options={[
                { value: 'company', label: 'Une société' },
                { value: 'person', label: 'Une personne' },
              ]}
            />
            <label>
              Nom
              <input name="name" required minLength={2} maxLength={140} data-first />
            </label>
            <label>
              Téléphone ou mail (facultatif)
              <input name="contact" maxLength={140} autoComplete="off" />
            </label>
          </>
        )}
        <Choice
          legend="Payer par"
          name="means"
          value={means}
          onChange={setMeans}
          options={[
            { value: 'mobile_money', label: 'Mobile money' },
            { value: 'bank', label: 'Virement' },
            ...(payee ? [] : [{ value: 'none', label: 'Espèces ou carte' }]),
          ]}
        />
        {means !== 'none' && (
          <label>
            Titulaire du compte
            <input name="holder" required minLength={3} maxLength={140} autoComplete="off" />
          </label>
        )}
        {means === 'bank' && (
          <label>
            RIB (23 caractères)
            <input name="rib" required maxLength={40} autoComplete="off" />
          </label>
        )}
        {means === 'mobile_money' && (
          <>
            <Choice
              legend="Opérateur"
              name="operator"
              value={operator}
              onChange={setOperator}
              options={[
                { value: 'airtel', label: 'Airtel Money' },
                { value: 'moov', label: 'Moov Money' },
              ]}
            />
            <label>
              Numéro
              <input
                name="phone"
                type="tel"
                inputMode="tel"
                required
                maxLength={24}
                placeholder="+241 …"
                autoComplete="off"
              />
            </label>
          </>
        )}
        <FormFoot
          outcome={
            payee
              ? 'La finance et le Président seront prévenus, et tout paiement attendra une nouvelle vérification.'
              : 'Seule la finance verra ces coordonnées ; elle les vérifie avant de payer.'
          }
          submit="Enregistrer"
          busy={busy}
          testId="payee-save"
        />
      </form>
    </Dialog>
  )
}
