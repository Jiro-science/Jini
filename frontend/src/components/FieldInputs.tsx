import type { SignatureField } from '../api'
import { inputFor, isAutomatic } from '../signatureFields'

// Champs à remplir en signant (porteur, 18/11/2026 : « déposer des documents, les remplir et
// les signer ») : texte, date, case à cocher, mention à recopier à l'identique. Les valeurs sont
// gravées dans le document scellé.
export default function FieldInputs({
  fields,
  values,
  onChange,
}: {
  fields: SignatureField[]
  values: Record<string, string>
  onChange: (values: Record<string, string>) => void
}) {
  const asked = fields.filter((f) => !isAutomatic(f, values))
  if (asked.length === 0) return null
  const set = (id: string, value: string) => onChange({ ...values, [id]: value })
  return (
    <fieldset className="card" data-testid="signature-fields">
      <legend>À remplir avant de signer</legend>
      {asked.map((field) =>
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
            {field.kind === 'mention' && <small> (recopiez : « {field.expected} »)</small>}
            <input
              {...inputFor(field.kind)}
              value={values[field.id] ?? ''}
              maxLength={200}
              required={field.required}
              data-testid="signature-field-input"
              onChange={(e) => set(field.id, e.target.value)}
            />
          </label>
        ),
      )}
    </fieldset>
  )
}
