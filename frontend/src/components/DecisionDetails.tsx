import { useEffect, useState } from 'react'

import { fetchAssets, fetchObjectives, fetchSignatures, fetchVault, type Person } from '../api'
import type { Details } from '../decisionDetails'
import { DECISION_FORMS, DECISION_LINKS } from '../labels'

type Choice = { type: string; id: string; label: string }

/** Forme, motifs, participants et lien : utiles au procès-verbal, jamais obligatoires. */
export default function DecisionDetails({
  people,
  value,
  onChange,
}: {
  people: Person[]
  value: Details
  onChange: (value: Details) => void
}) {
  const [choices, setChoices] = useState<Choice[]>([])
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    // Chaque liste selon les droits : celle qui est refusée manque, sans message.
    const none = (): Choice[] => []
    Promise.all([
      fetchObjectives(signal)
        .then((v) => v.objectives.map((o) => ({ type: 'objective', id: o.id, label: o.title })))
        .catch(none),
      fetchAssets(signal)
        .then((v) => v.assets.map((a) => ({ type: 'asset', id: a.id, label: a.name })))
        .catch(none),
      fetchSignatures(signal)
        .then((v) => v.sent.map((r) => ({ type: 'signature_request', id: r.id, label: r.title })))
        .catch(none),
      fetchVault(signal)
        .then((v) => v.documents.map((x) => ({ type: 'vault_document', id: x.id, label: x.title })))
        .catch(none),
    ]).then((all) => !signal.aborted && setChoices(all.flat()))
    return () => controller.abort()
  }, [])
  const set = (patch: Partial<Details>) => onChange({ ...value, ...patch })
  const toggle = (id: string) =>
    set({
      participants: value.participants.includes(id)
        ? value.participants.filter((p) => p !== id)
        : [...value.participants, id],
    })
  return (
    <details className="more" data-testid="decision-details">
      <summary>Forme, motifs et participants</summary>
      <label>
        Forme
        <select
          name="form"
          value={value.form}
          onChange={(e) => set({ form: e.target.value })}
          data-testid="decision-form"
        >
          <option value="">Non précisée</option>
          {Object.entries(DECISION_FORMS).map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <label>
        Motifs
        <textarea
          name="grounds"
          maxLength={2000}
          value={value.grounds}
          onChange={(e) => set({ grounds: e.target.value })}
        />
      </label>
      {people.length > 0 && (
        <fieldset className="choices">
          <legend>Participants</legend>
          {people.map((p) => (
            <label key={p.user_id} className="check">
              <input
                type="checkbox"
                checked={value.participants.includes(p.user_id)}
                onChange={() => toggle(p.user_id)}
              />{' '}
              {p.given_name} {p.family_name}
            </label>
          ))}
        </fieldset>
      )}
      <label>
        Autres participants, séparés par une virgule
        <input
          name="others"
          maxLength={500}
          value={value.others}
          onChange={(e) => set({ others: e.target.value })}
        />
      </label>
      {choices.length > 0 && (
        <label>
          Se rattache à
          <select
            name="link"
            value={value.link}
            onChange={(e) => set({ link: e.target.value })}
            data-testid="decision-link"
          >
            <option value="">Rien</option>
            {Object.entries(DECISION_LINKS).map(([type, label]) => {
              const some = choices.filter((c) => c.type === type)
              return (
                some.length > 0 && (
                  <optgroup key={type} label={label}>
                    {some.map((c) => (
                      <option key={c.id} value={`${type}:${c.id}`}>
                        {c.label}
                      </option>
                    ))}
                  </optgroup>
                )
              )
            })}
          </select>
        </label>
      )}
    </details>
  )
}
