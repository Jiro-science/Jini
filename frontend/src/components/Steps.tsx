import { useEffect, useRef, useState, type ReactNode } from 'react'

import { MissingNotice } from './Fields'
import Icon from './Icon'
import { useMissing } from './useMissing'
import { usePhone } from './usePhone'

/**
 * Un long formulaire en étapes sur téléphone, d'un seul tenant sur ordinateur. Chaque étape est
 * vérifiée avant la suivante ; `review`, la dernière sur téléphone, relit ce qui part. `foot` : le
 * bas habituel du formulaire (`FormFoot`), montré à la dernière étape avec « Retour ».
 */
export default function Steps({
  steps,
  review,
  foot,
}: {
  steps: { title: string; content: ReactNode }[]
  review: { title: string; content: ReactNode }
  foot: (back: ReactNode) => ReactNode
}) {
  const phone = usePhone()
  const [at, setAt] = useState(0)
  const box = useRef<HTMLDivElement>(null)
  const all = [...steps, review]
  const last = all.length - 1
  const [missing, setMissing] = useMissing(box)
  // Un champ refusé sur une étape repliée : le navigateur n'envoie rien et ne montre rien. On y
  // revient, puis le champ dit ce qui ne va pas.
  const refused = useRef<HTMLInputElement>(null)
  useEffect(() => {
    refused.current?.reportValidity()
    refused.current = null
  }, [at])

  function go(next: number) {
    setAt(next)
    setMissing(null)
    box.current?.closest('dialog')?.scrollTo({ top: 0 })
  }
  function advance() {
    const fields = box.current?.querySelectorAll<HTMLInputElement>(
      `[data-step="${at}"] :is(input, select, textarea)`,
    )
    // Le premier champ refusé se montre avec son message.
    if ([...(fields ?? [])].every((field) => field.reportValidity())) go(at + 1)
  }

  if (!phone)
    return (
      <>
        {steps.map((step) => (
          <div key={step.title} className="step">
            {step.content}
          </div>
        ))}
        {foot(null)}
      </>
    )
  return (
    <div
      ref={box}
      className="stepped"
      onInvalidCapture={(event) => {
        const field = event.target as HTMLInputElement
        const step = Number(field.closest<HTMLElement>('[data-step]')?.dataset.step)
        if (step >= at || refused.current) return
        refused.current = field
        go(step)
      }}
      onKeyDown={(event) => {
        // « Entrée » avance, au lieu d'envoyer un formulaire que l'on n'a pas fini.
        if (event.key !== 'Enter' || at === last) return
        if (!(event.target instanceof HTMLInputElement)) return
        event.preventDefault()
        advance()
      }}
    >
      <ol className="progress" aria-label={`Étape ${at + 1} sur ${all.length}`}>
        {all.map((step, i) => (
          <li
            key={step.title}
            data-done={i <= at || undefined}
            aria-current={i === at ? 'step' : undefined}
          >
            {i + 1}. {step.title}
          </li>
        ))}
      </ol>
      {all.map((step, i) => (
        <div key={step.title} className="step" data-step={i} hidden={i !== at}>
          {step.content}
        </div>
      ))}
      {at === last ? (
        foot(<Back onBack={() => go(at - 1)} />)
      ) : (
        <div className="form-foot">
          {missing && <MissingNotice text={missing} />}
          <div>
            {at > 0 && <Back onBack={() => go(at - 1)} />}
            <button type="button" className="button" onClick={advance} data-testid="step-next">
              Continuer
              <Icon name="chevron" />
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

function Back({ onBack }: { onBack: () => void }) {
  return (
    <button type="button" className="button secondary" onClick={onBack} data-testid="step-back">
      Retour
    </button>
  )
}

/** Ce qui part, relu avant d'envoyer. */
export function Recap({
  amount,
  note,
  facts,
}: {
  amount?: string
  note?: string | null
  facts: [string, ReactNode][]
}) {
  return (
    <>
      {amount && (
        <p className="recap-amount">
          <strong>{amount}</strong>
          {note && <span>{note}</span>}
        </p>
      )}
      <dl className="recap">
        {facts.map(
          ([label, value]) =>
            value && (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ),
        )}
      </dl>
    </>
  )
}
