import { useEffect, useId, useRef, useState, type ReactNode } from 'react'

import { equivalent, formatDay, groupDigits, isoToday, shiftDay } from '../format'
import { matches } from '../matches'
import Icon from './Icon'
import { useMissing } from './useMissing'
import { focusField } from './usePhone'

// Standard des formulaires (docs/agents/FORMULAIRES.md) : le champ principal en grand, les choix
// courts en pastilles ou en cartes, le facultatif derrière un « + », et en bas une phrase qui dit
// ce qui va se passer. Les champs simples restent un `label` autour d'un `input` : leur case douce
// vient de forms.css.

export type Option = { value: string; label: string; help?: string }

/** Un choix parmi quelques-uns, en pastilles ; avec `cards`, en cartes expliquées. De vrais boutons
 * radio : ils se lisent dans un `FormData` et au clavier. */
export function Choice({
  legend,
  name,
  options,
  value,
  defaultValue,
  onChange,
  cards = false,
  required = true,
  disabled = false,
  testId,
}: {
  legend: string
  name: string
  options: readonly Option[]
  value?: string
  defaultValue?: string
  onChange?: (value: string) => void
  cards?: boolean
  required?: boolean
  disabled?: boolean
  testId?: string
}) {
  // Le nom sert aussi de groupe : deux formulaires ouverts ne partagent pas leurs boutons.
  return (
    <fieldset
      className={cards ? `choice cards ${name}` : 'choice'}
      disabled={disabled}
      data-testid={testId}
    >
      <legend>{legend}</legend>
      <div>
        {options.map((option) => (
          <label key={option.value}>
            <input
              type="radio"
              name={name}
              value={option.value}
              required={required}
              {...(value === undefined
                ? { defaultChecked: option.value === defaultValue }
                : { checked: option.value === value })}
              onChange={() => onChange?.(option.value)}
            />
            <span>
              {cards ? <strong>{option.label}</strong> : option.label}
              {cards && option.help && <small>{option.help}</small>}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  )
}

/** Pastilles jusqu'à huit choix, liste déroulante au-delà. */
export function ShortChoice({
  legend,
  name,
  options,
  value,
  onChange,
}: {
  legend: string
  name: string
  options: readonly Option[]
  value: string
  onChange: (value: string) => void
}) {
  if (options.length <= 8)
    return (
      <Choice legend={legend} name={name} options={options} value={value} onChange={onChange} />
    )
  return (
    <label>
      {legend}
      <select name={name} value={value} onChange={(event) => onChange(event.target.value)}>
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  )
}

/** Le montant, en vedette : le curseur y est à l'ouverture. */
export function AmountField({
  label,
  name,
  value,
  defaultValue = '',
  onChange,
  currency = 'XAF',
  onCurrency,
  required = true,
  first = true,
  integer = false,
  price = false,
  negative = false,
  readOnly = false,
  unit,
  hint,
}: {
  label: string
  name: string
  value?: string
  defaultValue?: string
  onChange?: (value: string) => void
  currency?: string
  /** Donné : la personne choisit entre XAF et EUR. */
  onCurrency?: (currency: string) => void
  required?: boolean
  first?: boolean
  /** Un nombre entier, même quand ce n'est pas de l'argent. */
  integer?: boolean
  /** Le prix d'une action, le seul montant en XAF qui peut avoir des centimes. */
  price?: boolean
  /** Une correction peut diminuer. */
  negative?: boolean
  /** Calculé par Jini : se lit, ne se saisit pas. */
  readOnly?: boolean
  /** Autre chose que de l'argent (« actions ») : pas d'équivalent. */
  unit?: string
  hint?: ReactNode
}) {
  const [own, setOwn] = useState(() => groupDigits(defaultValue))
  // Un montant prérempli se lit groupé ; pendant la frappe, rien ne bouge sous le curseur.
  const [typing, setTyping] = useState(false)
  const raw = value ?? own
  const shown = typing ? raw : groupDigits(raw)
  const set = (next: string) => {
    setOwn(next)
    onChange?.(next)
  }
  const group = useId()
  const francs = !unit && !price && currency === 'XAF'
  const whole = integer || francs
  return (
    <div className="hero amount-field">
      <label>
        {label}
        <span data-long={shown.length > 12 || undefined}>
          <input
            name={name}
            required={required}
            // Le clavier à chiffres d'un téléphone n'a pas toujours le signe moins.
            inputMode={negative ? 'text' : whole ? 'numeric' : 'decimal'}
            autoComplete="off"
            pattern={`${negative ? '-?' : ''}[0-9 ]+${whole ? '' : '([.,][0-9]{1,2})?'}`}
            title={
              francs
                ? "Un montant entier, par exemple 25 000 : le franc CFA n'a pas de centimes"
                : 'Un nombre, par exemple 25 000'
            }
            placeholder="0"
            value={shown}
            readOnly={readOnly}
            size={Math.max(shown.length, 1)}
            onChange={(event) => {
              setTyping(true)
              set(event.target.value)
            }}
            onBlur={() => {
              setTyping(false)
              if (!readOnly) set(groupDigits(shown))
            }}
            {...(first && { 'data-first': true })}
          />
          <span aria-hidden="true">{unit ?? currency}</span>
        </span>
      </label>
      {onCurrency && (
        <div className="segmented small" role="radiogroup" aria-label="Devise">
          {['XAF', 'EUR'].map((code) => (
            <label key={code}>
              <input
                type="radio"
                name={`currency-${group}`}
                value={code}
                checked={currency === code}
                onChange={() => onCurrency(code)}
              />
              {code}
            </label>
          ))}
        </div>
      )}
      {!unit && equivalent(shown, currency) && <small>{equivalent(shown, currency)}</small>}
      {hint && <small>{hint}</small>}
    </div>
  )
}

/** Une date au style des champs, relue en français sous le doigt (« 1er janvier 2027 »), quelle
 * que soit la langue du navigateur. */
export function DateField({
  label,
  name,
  value,
  defaultValue = '',
  onChange,
  required = false,
  min,
  max,
  first = false,
}: {
  label: string
  name?: string
  value?: string
  defaultValue?: string
  onChange?: (value: string) => void
  required?: boolean
  min?: string
  max?: string
  first?: boolean
}) {
  const [own, setOwn] = useState(defaultValue)
  const shown = value ?? own
  return (
    <label className="date-field" data-filled={shown !== '' || undefined}>
      {label}
      <input
        type="date"
        name={name}
        value={shown}
        required={required}
        min={min}
        max={max}
        onChange={(event) => {
          setOwn(event.target.value)
          onChange?.(event.target.value)
        }}
        {...(first && { 'data-first': true })}
      />
      <span aria-hidden="true">
        {/^\d{4}-\d{2}-\d{2}$/.test(shown) ? formatDay(shown) : 'Choisir une date'}
      </span>
    </label>
  )
}

const SHORT_DAY = new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'short' })

/** Une date presque toujours récente : « Aujourd'hui, 23 déc. », « Hier », « Autre date… ». */
export function RecentDay({
  label,
  name,
  value,
  defaultValue,
  onChange,
  max,
}: {
  label: string
  name: string
  value?: string
  defaultValue?: string
  onChange?: (value: string) => void
  max?: string
}) {
  const [today] = useState(isoToday)
  const yesterday = shiftDay(today, -1)
  const [own, setOwn] = useState(defaultValue ?? today)
  const shown = value ?? own
  const [other, setOther] = useState(shown !== today && shown !== yesterday)
  const group = useId()
  const set = (next: string) => {
    setOwn(next)
    onChange?.(next)
  }
  const kind = other ? 'other' : shown === today ? 'today' : 'yesterday'
  const pick = (next: string) => {
    setOther(next === 'other')
    if (next === 'today') set(today)
    if (next === 'yesterday') set(yesterday)
  }
  return (
    <div className="recent-day">
      <Choice
        legend={label}
        name={`day-${group}`}
        value={kind}
        onChange={pick}
        options={[
          {
            value: 'today',
            label: `Aujourd'hui, ${SHORT_DAY.format(new Date(`${today}T12:00:00`))}`,
          },
          { value: 'yesterday', label: 'Hier' },
          { value: 'other', label: 'Autre date…' },
        ]}
        testId={`${name}-day`}
      />
      {other ? (
        <DateField label="Autre date" name={name} value={shown} onChange={set} max={max} required />
      ) : (
        <input type="hidden" name={name} value={shown} />
      )}
    </div>
  )
}

/** Le facultatif derrière un « + » ; une valeur déjà remplie s'affiche ouverte. */
export function Optional({
  label,
  open: initially = false,
  children,
  testId,
}: {
  label: string
  open?: boolean
  children: ReactNode
  testId?: string
}) {
  const [open, setOpen] = useState(initially)
  const box = useRef<HTMLDivElement>(null)
  const [asked, setAsked] = useState(false)
  // Le bouton disparaît : le curseur passe au champ qui vient de s'ouvrir.
  useEffect(() => {
    if (asked) focusField(box.current?.querySelector<HTMLElement>('input, select, textarea'))
  }, [asked])
  if (open)
    return (
      <div ref={box} className="optional">
        {children}
      </div>
    )
  return (
    <button
      type="button"
      className="add-link button"
      onClick={() => {
        setOpen(true)
        setAsked(true)
      }}
      data-testid={testId}
    >
      <Icon name="plus" />
      {label} (facultatif)
    </button>
  )
}

/** Le bas d'un formulaire : ce qui va se passer, puis le bouton qui dit ce qu'il fait. Un bouton
 * grisé n'explique rien : avec `missing`, il reste actif et dit ce qui manque. */
export function FormFoot({
  outcome,
  submit,
  busy = false,
  missing,
  testId,
  children,
}: {
  outcome?: ReactNode
  submit: string
  busy?: boolean
  /** Ce qu'il faut encore faire et que les champs ne disent pas eux-mêmes ; vide : tout y est. */
  missing?: string | false | null
  testId?: string
  /** Autres boutons, à gauche du principal. */
  children?: ReactNode
}) {
  const foot = useRef<HTMLDivElement>(null)
  const [refused, setRefused] = useMissing(foot)
  // Le manque comblé (une personne choisie, un nom changé), la phrase n'a plus lieu d'être.
  const [told, setTold] = useState(missing)
  if (told !== missing) {
    setTold(missing)
    setRefused(null)
  }
  return (
    <div ref={foot} className="form-foot">
      {refused ? (
        <MissingNotice text={refused} />
      ) : (
        outcome && (
          <p>
            <Icon name="info" />
            <span>{outcome}</span>
          </p>
        )
      )}
      <div>
        {children}
        <button
          type="submit"
          className="button"
          disabled={busy}
          onClick={(event) => {
            // Un champ vide passe d'abord : le navigateur y mène.
            if (!missing || !event.currentTarget.form?.checkValidity()) return
            event.preventDefault()
            setRefused(missing)
          }}
          data-testid={testId}
        >
          <Icon name="check" />
          {busy ? 'Un instant…' : submit}
        </button>
      </div>
    </div>
  )
}

export function MissingNotice({ text }: { text: string }) {
  return (
    <p className="form-missing" role="status" data-testid="form-missing">
      <Icon name="alert" />
      <span>{text}</span>
    </p>
  )
}

/** Plusieurs choix à cocher (pôles, personnes) ; au-delà de huit, une recherche les précède. */
export function CheckList({
  legend,
  options,
  value,
  onChange,
  empty,
  testId,
  itemTestId,
}: {
  legend: string
  options: readonly { id: string; name: string }[]
  value: readonly string[]
  onChange: (value: string[]) => void
  empty?: string
  testId?: string
  itemTestId?: string
}) {
  const [search, setSearch] = useState('')
  const long = options.length > 8
  return (
    <fieldset className="check-list" data-testid={testId}>
      <legend>
        {legend}
        {value.length > 0 && <small> {value.length}</small>}
      </legend>
      {long && (
        <input
          type="search"
          placeholder="Chercher"
          aria-label={`Chercher : ${legend}`}
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
      )}
      {options.length === 0 && empty && <p>{empty}</p>}
      <div>
        {options
          .filter((o) => !long || matches(o.name, search))
          .map((option) => (
            <label key={option.id} className="check">
              <input
                type="checkbox"
                checked={value.includes(option.id)}
                onChange={() =>
                  onChange(
                    value.includes(option.id)
                      ? value.filter((id) => id !== option.id)
                      : [...value, option.id],
                  )
                }
                data-testid={itemTestId}
              />
              {option.name}
            </label>
          ))}
      </div>
    </fieldset>
  )
}

/** « Pourquoi », demandé presque partout (RG-18). */
export function Why({
  name = 'rationale',
  label = 'Pourquoi',
  placeholder,
  value,
  onChange,
  required = true,
  first = false,
  testId,
}: {
  name?: string
  label?: string
  placeholder?: string
  value: string
  onChange: (value: string) => void
  required?: boolean
  first?: boolean
  testId?: string
}) {
  return (
    <label>
      {label}
      <input
        name={name}
        required={required}
        minLength={3}
        maxLength={500}
        placeholder={placeholder}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        data-testid={testId}
        {...(first && { 'data-first': true })}
      />
    </label>
  )
}
