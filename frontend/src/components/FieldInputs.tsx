import type { SignatureField } from '../api'
import { AUTO_KINDS } from '../signatureFields'

const PLACEHOLDERS: Record<string, string> = {
  phone: '+241 …',
  number: 'ex. 12,5',
  amount: 'ex. 1 500 000 (FCFA)',
  address: 'Quartier, ville',
}

// Champs à remplir en signant (porteur, 18/11/2026 : « déposer des documents, les remplir et
// les signer ») : texte, date, case à cocher, mention à recopier à l'identique. Les valeurs sont
// gravées dans le document scellé.
// Aperçu du montant tel qu'il sera écrit (chiffres groupés à la gabonaise).
function amountPreview(raw: string | undefined): string {
  const digits = (raw ?? '').replace(/[\s.]|FCFA|XAF/g, '')
  if (!/^\d+$/.test(digits) || Number(digits) <= 0) return ''
  return `${digits.replace(/^0+/, '').replace(/\B(?=(\d{3})+(?!\d))/g, ' ')} FCFA`
}

export default function FieldInputs({
  fields,
  values,
  onChange,
  declaredName = false,
}: {
  fields: SignatureField[]
  values: Record<string, string>
  onChange: (values: Record<string, string>) => void
  // Signataire extérieur : son nom, pré-rempli, est à confirmer ou corriger par lui.
  declaredName?: boolean
}) {
  // Nom, mail et date de signature : écrits par Jini, rien à saisir.
  const shown = fields.filter(
    (f) => !AUTO_KINDS.includes(f.kind) || (declaredName && f.kind === 'full_name'),
  )
  if (shown.length === 0) return null
  const set = (id: string, value: string) => onChange({ ...values, [id]: value })
  return (
    <fieldset className="card" data-testid="signature-fields">
      <legend>À remplir avant de signer</legend>
      {shown.map((field) =>
        field.kind === 'checkbox' ? (
          <label key={field.id} className="check">
            <input
              type="checkbox"
              checked={values[field.id] === 'oui'}
              onChange={(e) => set(field.id, e.target.checked ? 'oui' : 'non')}
            />{' '}
            {field.label}
            {field.required && ' *'}
          </label>
        ) : (
          <label key={field.id}>
            {field.label}
            {field.required && ' *'}
            {field.kind === 'mention' && <small> (recopiez : « {field.expected} »)</small>}
            {field.kind === 'full_name' && <small> (vérifiez ou corrigez votre nom)</small>}
            <input
              type={field.kind === 'date' ? 'date' : field.kind === 'phone' ? 'tel' : 'text'}
              inputMode={
                field.kind === 'amount'
                  ? 'numeric'
                  : field.kind === 'number'
                    ? 'decimal'
                    : undefined
              }
              autoComplete={field.kind === 'address' ? 'street-address' : undefined}
              placeholder={PLACEHOLDERS[field.kind]}
              value={values[field.id] ?? ''}
              maxLength={200}
              required={field.required}
              data-testid="signature-field-input"
              onChange={(e) => set(field.id, e.target.value)}
            />
            {field.kind === 'amount' && amountPreview(values[field.id]) && (
              <small data-testid="signature-amount-preview">
                {amountPreview(values[field.id])} : écrit aussi en toutes lettres dans le document
              </small>
            )}
          </label>
        ),
      )}
    </fieldset>
  )
}
