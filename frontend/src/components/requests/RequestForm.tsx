import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'

import { uploadFile, type ExpenseView } from '../../api'
import {
  fetchPayees,
  fetchRequestChoices,
  fetchRoom,
  FUNDING,
  PERIODICITY,
  plainAmount,
  type Funding,
  type Payee,
  type RequestChoices,
} from '../../expenseRequests'
import { amountOf, equivalent, formatDay, formatXaf, isoToday, shiftDay } from '../../format'
import { AmountField, Choice, DateField, FormFoot, Optional, ShortChoice, Why } from '../Fields'
import FileDrop from '../FileDrop'
import Icon from '../Icon'
import Steps, { Recap } from '../Steps'
import { focusField } from '../usePhone'
import PayeeForm from './PayeeForm'

const EUR = 655.957
type Part = { due_on: string; value: string }

/** « Demander une dépense » : quoi et combien, pour qui et qui paie, vérifier. */
export default function RequestForm({
  view,
  head,
  onSubmit,
}: {
  view: ExpenseView
  /** Le choix fait au premier écran, rappelé en haut du formulaire. */
  head: ReactNode
  onSubmit: (body: Record<string, unknown>) => Promise<boolean>
}) {
  const [today] = useState(isoToday)
  const [form, setForm] = useState(() => ({
    department_id: view.departments[0]?.id ?? '',
    category_id: view.categories[0]?.id ?? '',
    amount: '',
    currency: 'XAF',
    wanted_on: '',
    description: '',
    rationale: '',
    funding: 'company' as Funding,
    who: 'me',
    beneficiary_id: '',
    payee_id: '',
    conflict_id: '',
    conflict_reason: '',
    objective_id: '',
    program_id: '',
    phase_id: '',
    periodicity: '',
    share_department: '',
    share_amount: '',
    // Sans réponse d'avance : la question ne se passe pas sans être lue.
    nature: '',
  }))
  const [parts, setParts] = useState<Part[] | null>(null)
  const [files, setFiles] = useState<File[]>([])
  const [busy, setBusy] = useState(false)
  const [unsent, setUnsent] = useState(false)
  const [choices, setChoices] = useState<RequestChoices | null>(null)
  const [payees, setPayees] = useState<Payee[]>([])
  const [adding, setAdding] = useState(false)
  const room = useRoom(form.department_id, form.wanted_on || today)
  type Key = keyof typeof form
  const set = (key: Key) => (value: string) => setForm((f) => ({ ...f, [key]: value }))

  useEffect(() => {
    const controller = new AbortController()
    fetchRequestChoices(controller.signal).then(setChoices, () => undefined)
    fetchPayees(controller.signal).then(setPayees, () => undefined)
    return () => controller.abort()
  }, [])

  const amount = amountOf(form.amount)
  const xaf = amount === null ? 0 : form.currency === 'EUR' ? Math.round(amount * EUR) : amount
  const recurring = form.periodicity !== ''
  const splits = parts !== null && !recurring && form.share_department === ''
  const department = view.departments.find((d) => d.id === form.department_id)?.name
  const program = choices?.programs.find((p) => p.id === form.program_id)
  const receiver =
    form.who === 'colleague'
      ? choices?.people.find((p) => p.id === form.beneficiary_id)?.name
      : form.who === 'outside'
        ? payees.find((p) => p.id === form.payee_id)?.name
        : 'Moi ou mon pôle'

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setUnsent(false)
    try {
      const file_ids = await Promise.all(files.map(async (f) => (await uploadFile(f)).id))
      await onSubmit({
        department_id: form.department_id,
        category_id: form.category_id,
        description: form.description,
        rationale: form.rationale,
        amount: plainAmount(form.amount),
        currency: form.currency,
        wanted_on: form.wanted_on,
        funding: recurring ? 'company' : form.funding,
        beneficiary_id: form.who === 'colleague' ? form.beneficiary_id : null,
        payee_id: form.who === 'outside' ? form.payee_id : null,
        conflict_id: form.conflict_id || null,
        conflict_reason: form.conflict_id ? form.conflict_reason : null,
        objective_id: form.objective_id || null,
        program_id: form.program_id || null,
        phase_id: form.phase_id || null,
        periodicity: form.periodicity || null,
        durable: form.nature === 'asset',
        installments: splits
          ? parts.map((p) => ({ due_on: p.due_on, percent: Number(p.value) }))
          : [],
        share:
          form.share_department && !recurring
            ? { department_id: form.share_department, amount: plainAmount(form.share_amount) }
            : null,
        file_ids,
      })
    } catch {
      setUnsent(true)
    } finally {
      setBusy(false)
    }
  }

  const what = (
    <>
      {head}
      <AmountField
        label="Montant estimé"
        name="amount"
        value={form.amount}
        onChange={set('amount')}
        currency={form.currency}
        onCurrency={set('currency')}
        hint={
          room !== null && (
            <span data-testid="request-room" data-over={xaf > room || undefined}>
              {xaf > room
                ? `Budget du mois dépassé de ${formatXaf(xaf - room)}, demandes en attente comprises : le Président validera aussi.`
                : `Budget restant du pôle : ${formatXaf(room)}. Reste après cette demande : ${formatXaf(room - xaf)}.`}
            </span>
          )
        }
      />
      <label>
        Description
        <input
          name="description"
          required
          minLength={3}
          maxLength={500}
          placeholder="Ex. : deux ordinateurs portables"
          value={form.description}
          onChange={(e) => set('description')(e.target.value)}
        />
      </label>
      <Choice
        legend="Que demandez-vous ?"
        name="nature"
        cards
        value={form.nature}
        onChange={set('nature')}
        options={[
          {
            value: 'asset',
            label: 'Un bien qui reste',
            help: 'Ordinateur, véhicule, meuble… Il ira au patrimoine.',
          },
          {
            value: 'current',
            label: 'Une dépense courante',
            help: 'Transport, repas, fournitures, service…',
          },
        ]}
        testId="request-nature"
      />
      <Why
        placeholder="Ex. : remplacer les postes en panne"
        value={form.rationale}
        onChange={set('rationale')}
      />
      <DateField
        label="Pour quand"
        name="wanted_on"
        required
        min={today}
        value={form.wanted_on}
        onChange={set('wanted_on')}
      />
      <ShortChoice
        legend="Catégorie"
        name="category"
        value={form.category_id}
        onChange={set('category_id')}
        options={view.categories.map((c) => ({ value: c.id, label: c.name }))}
      />
      {view.departments.length > 1 && (
        <ShortChoice
          legend="Pôle"
          name="department"
          value={form.department_id}
          onChange={set('department_id')}
          options={view.departments.map((d) => ({ value: d.id, label: d.name }))}
        />
      )}
      <Optional label="Elle revient régulièrement" testId="request-recurring">
        <Choice
          legend="Elle revient"
          name="periodicity"
          value={form.periodicity}
          onChange={set('periodicity')}
          required={false}
          options={[
            { value: '', label: 'Une seule fois' },
            ...Object.entries(PERIODICITY).map(([value, label]) => ({ value, label })),
          ]}
        />
        {recurring && (
          <p className="discreet">
            Une fois accordée, elle devient un engagement : ses échéances se créent toutes seules.
          </p>
        )}
      </Optional>
    </>
  )

  const who = (
    <>
      {!recurring && (
        <Choice
          legend="Qui paie ?"
          name="funding"
          cards
          value={form.funding}
          onChange={set('funding')}
          options={Object.entries(FUNDING).map(([value, text]) => ({ value, ...text }))}
        />
      )}
      <Choice
        legend="Pour qui ?"
        name="who"
        value={form.who}
        onChange={set('who')}
        options={[
          { value: 'me', label: 'Moi ou mon pôle' },
          { value: 'colleague', label: 'Un collègue' },
          { value: 'outside', label: 'Une société ou une personne extérieure' },
        ]}
      />
      {form.who === 'colleague' && (
        <Pick
          label="Collègue"
          name="beneficiary"
          options={choices?.people ?? []}
          value={form.beneficiary_id}
          onChange={set('beneficiary_id')}
          required
        />
      )}
      {form.who === 'outside' && (
        <>
          <Pick
            label="Bénéficiaire"
            name="payee"
            options={payees}
            value={form.payee_id}
            onChange={set('payee_id')}
            required
          />
          <button
            type="button"
            className="add-link button"
            onClick={() => setAdding(true)}
            data-testid="request-payee-new"
          >
            <Icon name="plus" />
            Nouveau bénéficiaire
          </button>
        </>
      )}
      <FileDrop
        label="Joindre un devis (facultatif)"
        joined="Il aide à décider."
        files={files}
        multiple
        onFiles={setFiles}
        testId="request-files"
      />
      {!recurring && form.share_department === '' && (
        <Installments
          parts={parts}
          start={form.wanted_on || today}
          amount={xaf}
          deposit={choices?.deposit_max_percent ?? 50}
          onChange={setParts}
        />
      )}
      <Optional label="Lien avec quelqu'un de l'entreprise" testId="request-conflict">
        <p className="discreet">
          Par exemple, la société d'un proche. Cette personne ne validera pas et ne paiera pas.
        </p>
        <Pick
          label="Qui"
          name="conflict"
          options={choices?.people ?? []}
          value={form.conflict_id}
          onChange={set('conflict_id')}
          none="Personne"
        />
        {form.conflict_id && (
          <label>
            Quel lien
            <input
              name="conflict_reason"
              required
              minLength={3}
              maxLength={200}
              value={form.conflict_reason}
              onChange={(e) => set('conflict_reason')(e.target.value)}
            />
          </label>
        )}
      </Optional>
      {!!choices && (choices.objectives.length > 0 || choices.programs.length > 0) && (
        <Optional label="Relier à un objectif ou à un programme" testId="request-links">
          {choices.objectives.length > 0 && (
            <Pick
              label="Objectif"
              name="objective"
              options={choices.objectives}
              value={form.objective_id}
              onChange={set('objective_id')}
              none="Aucun"
            />
          )}
          {choices.programs.length > 0 && (
            <Pick
              label="Programme d'investissement"
              name="program"
              options={choices.programs}
              value={form.program_id}
              onChange={(value) => setForm({ ...form, program_id: value, phase_id: '' })}
              none="Aucun"
            />
          )}
          {program && program.phases.length > 0 && (
            <Pick
              label="Poste budgété"
              name="phase"
              options={program.phases}
              value={form.phase_id}
              onChange={set('phase_id')}
              none="Aucun"
            />
          )}
        </Optional>
      )}
      {!recurring && !parts && !!choices && choices.departments.length > 1 && (
        <Optional label="Partager avec un autre pôle" testId="request-share">
          <Pick
            label="Autre pôle"
            name="share_department"
            options={choices.departments.filter((d) => d.id !== form.department_id)}
            value={form.share_department}
            onChange={set('share_department')}
            none="Aucun"
          />
          {form.share_department && (
            <label>
              Sa part, en {form.currency}
              <input
                name="share_amount"
                required
                inputMode="decimal"
                pattern="[0-9 ]+([.,][0-9]{1,2})?"
                value={form.share_amount}
                onChange={(e) => set('share_amount')(e.target.value)}
              />
            </label>
          )}
        </Optional>
      )}
    </>
  )

  const beyond = room !== null && xaf > room
  return (
    <>
      <form className="form" onSubmit={(event) => void submit(event)} data-testid="request-submit">
        <h2>Demander une dépense</h2>
        {unsent && (
          <p role="alert" className="notice">
            Devis refusé : PDF, photo, Word ou Excel, 20 Mo au plus.
          </p>
        )}
        <Steps
          steps={[
            { title: 'Quoi et combien', content: what },
            { title: 'Pour qui', content: who },
          ]}
          review={{
            title: 'Vérifier',
            content: (
              <Recap
                amount={`${form.amount || '0'} ${form.currency}`}
                note={[equivalent(form.amount, form.currency), files.length > 0 && 'devis joint']
                  .filter(Boolean)
                  .join(' · ')}
                facts={[
                  ['Description', form.description],
                  ['Patrimoine', form.nature === 'asset' && 'Oui, ce bien y sera ajouté'],
                  ['Pourquoi', form.rationale],
                  ['Pour quand', form.wanted_on && formatDay(form.wanted_on)],
                  ['Pour qui', receiver],
                  ['Qui paie', FUNDING[recurring ? 'company' : form.funding].label],
                  ['Revient', PERIODICITY[form.periodicity]],
                  [
                    'En plusieurs fois',
                    splits && parts.map((p) => `${p.value} % le ${formatDay(p.due_on)}`).join(', '),
                  ],
                  ['Pôle', department],
                  ['Budget', beyond && 'Dépassé : le Président validera aussi'],
                ]}
              />
            ),
          }}
          foot={(back) => (
            <FormFoot
              outcome={
                beyond
                  ? 'Le budget du pôle est dépassé : votre valideur, puis le Président décideront.'
                  : "Votre valideur sera prévenu. Rien n'est payé avant son accord."
              }
              submit="Envoyer la demande"
              busy={busy}
              testId="request-save"
            >
              {back}
            </FormFoot>
          )}
        />
      </form>
      {adding && (
        <PayeeForm
          onClose={() => setAdding(false)}
          onDone={(created) => {
            setAdding(false)
            if (!created) return
            setPayees((all) => [...all, created])
            set('payee_id')(created.id)
          }}
        />
      )}
    </>
  )
}

/** Budget restant du pôle, relu quand le pôle ou le mois change. */
function useRoom(department: string, day: string): number | null {
  const key = `${department} ${day.slice(0, 7)}`
  const [found, setFound] = useState<{ key: string; left: number | null } | null>(null)
  useEffect(() => {
    const [id = '', month = ''] = key.split(' ')
    if (!id || !/^\d{4}-\d{2}$/.test(month)) return
    const controller = new AbortController()
    fetchRoom(id, `${month}-01`, controller.signal).then(
      (left) => setFound({ key, left }),
      () => undefined,
    )
    return () => controller.abort()
  }, [key])
  return found?.key === key ? found.left : null
}

function Pick({
  label,
  name,
  options,
  value,
  onChange,
  required = false,
  none = 'Choisir…',
}: {
  label: string
  name: string
  options: readonly { id: string; name: string }[]
  value: string
  onChange: (value: string) => void
  required?: boolean
  none?: string
}) {
  return (
    <label>
      {label}
      <select
        name={name}
        required={required}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      >
        <option value="">{none}</option>
        {options.map((o) => (
          <option key={o.id} value={o.id}>
            {o.name}
          </option>
        ))}
      </select>
    </label>
  )
}

/** Échéancier en parts du total : un acompte, puis le solde. */
function Installments({
  parts,
  start,
  amount,
  deposit,
  onChange,
}: {
  parts: Part[] | null
  start: string
  amount: number
  deposit: number
  onChange: (parts: Part[] | null) => void
}) {
  const box = useRef<HTMLFieldSetElement>(null)
  const [asked, setAsked] = useState(false)
  // Le bouton disparaît : le curseur passe à l'acompte.
  useEffect(() => {
    if (asked) focusField(box.current?.querySelector('input'))
  }, [asked])
  if (!parts) {
    const first = Math.min(40, deposit)
    return (
      <button
        type="button"
        className="add-link button"
        onClick={() => {
          onChange([
            { due_on: start, value: String(first) },
            { due_on: shiftDay(start, 30), value: String(100 - first) },
          ])
          setAsked(true)
        }}
        data-testid="request-split"
      >
        <Icon name="plus" />
        Payer en plusieurs fois (facultatif)
      </button>
    )
  }
  const total = parts.reduce((sum, p) => sum + Number(p.value || 0), 0)
  const change = (at: number, next: Partial<Part>) =>
    onChange(parts.map((p, i) => (i === at ? { ...p, ...next } : p)))
  return (
    <fieldset ref={box} className="installments" data-testid="request-installments">
      <legend>En plusieurs fois</legend>
      {parts.map((part, i) => (
        <div key={i} className="installment">
          <label>
            {i === 0 ? 'Acompte (%)' : i === parts.length - 1 ? 'Solde (%)' : 'Versement (%)'}
            <input
              inputMode="numeric"
              pattern="[1-9][0-9]?"
              required
              value={part.value}
              onChange={(e) => change(i, { value: e.target.value })}
              name={`percent-${i}`}
            />
            {amount > 0 && <small>{formatXaf((amount * Number(part.value || 0)) / 100)}</small>}
          </label>
          <DateField
            label="Le"
            name={`due-${i}`}
            required
            min={i > 0 ? parts[i - 1]?.due_on : undefined}
            value={part.due_on}
            onChange={(value) => change(i, { due_on: value })}
          />
        </div>
      ))}
      <p role="status" className={total === 100 ? 'discreet' : 'missing'}>
        {total === 100
          ? `Total : 100 %. Acompte de ${deposit} % au plus.`
          : `Total : ${total} %. Il doit faire 100 %.`}
      </p>
      <div className="actions">
        <button
          type="button"
          className="button secondary"
          onClick={() => {
            onChange(null)
            setAsked(false)
          }}
        >
          En une seule fois
        </button>
        {parts.length < 12 && (
          <button
            type="button"
            className="button secondary"
            onClick={() =>
              onChange([
                ...parts,
                { due_on: shiftDay(parts.at(-1)?.due_on ?? start, 30), value: '' },
              ])
            }
          >
            Ajouter un versement
          </button>
        )}
      </div>
    </fieldset>
  )
}
