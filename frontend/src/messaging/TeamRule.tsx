import { useEffect, useId, useState, type FormEvent } from 'react'

import Dialog from '../components/Dialog'
import { Choice, FormFoot } from '../components/Fields'
import {
  fetchExclusions,
  readmitMember,
  type Exclusion,
  type Overview,
  type Rule,
  type RuleKind,
  type Team,
} from './api'
import { failureOf } from './failure'
import { RULE_LABELS, ruleReady } from './rule'

// Équipe manuelle ou automatique (ADR-0056) : le choix à la création et dans les réglages, puis
// l'exclusion exceptionnelle, réservée à la direction. Le serveur revérifie tout.

const HELP: Record<RuleKind, string> = {
  everyone: 'Associés extérieurs compris.',
  employees: 'Toute personne qui a une fonction, et les fondateurs.',
  shareholders: 'Fondateurs et associés extérieurs.',
  departments: 'Les personnes rattachées à ces pôles.',
}

export function RuleField({
  overview,
  rule,
  onChange,
}: {
  overview: Overview
  rule: Rule | null
  onChange: (rule: Rule | null) => void
}) {
  const group = useId()
  const kinds = overview.team_rules
  // Jamais la règle la plus large sans l'avoir choisie.
  const usual = kinds.includes('employees') ? 'employees' : 'departments'
  const choose = (kind: RuleKind) => {
    // Un seul pôle possible : il est déjà choisi.
    const only = overview.rule_departments.length === 1 ? overview.rule_departments : []
    onChange({ kind, departments: kind === 'departments' ? only.map((d) => d.id) : [] })
  }
  return (
    <>
      <Choice
        legend="Qui en fait partie ?"
        name={`mode-${group}`}
        cards
        options={[
          { value: 'manual', label: "Les personnes que j'ajoute", help: 'Vous gérez la liste' },
          {
            value: 'automatic',
            label: 'Automatique',
            help: 'Jini tient la liste à jour selon une règle',
          },
        ]}
        value={rule ? 'automatic' : 'manual'}
        onChange={(next) => (next === 'manual' ? onChange(null) : choose(usual))}
        testId="team-mode"
      />
      {rule && (
        <>
          <Choice
            legend="Règle"
            name={`rule-${group}`}
            options={kinds.map((kind) => ({ value: kind, label: RULE_LABELS[kind] }))}
            value={rule.kind}
            onChange={(next) => choose(next as RuleKind)}
            testId="team-rule"
          />
          <p className="discreet">{HELP[rule.kind]}</p>
          {rule.kind === 'departments' && (
            <fieldset className="choice" data-testid="team-departments">
              <legend>Pôles</legend>
              <div>
                {overview.rule_departments.map((d) => (
                  <label key={d.id}>
                    <input
                      type="checkbox"
                      checked={rule.departments.includes(d.id)}
                      onChange={(event) =>
                        onChange({
                          ...rule,
                          departments: event.target.checked
                            ? [...rule.departments, d.id]
                            : rule.departments.filter((id) => id !== d.id),
                        })
                      }
                    />
                    <span>{d.name}</span>
                  </label>
                ))}
              </div>
            </fieldset>
          )}
        </>
      )}
    </>
  )
}

/** Dans les réglages : changer de mode ou de règle, en disant d'abord ce que cela change. */
export function ChangeRule({
  team,
  overview,
  onSave,
  onClose,
}: {
  team: Team
  overview: Overview
  onSave: (rule: Rule | null) => Promise<boolean>
  onClose: () => void
}) {
  const current: Rule | null = team.rule && {
    kind: team.rule.kind,
    departments: team.rule.departments.map((d) => d.id),
  }
  const [rule, setRule] = useState(current)
  const [busy, setBusy] = useState(false)
  const mark = (r: Rule | null) => (r ? [r.kind, ...[...r.departments].sort()].join() : '')
  const same = mark(rule) === mark(current)
  return (
    <Dialog label="Qui en fait partie ?" onClose={onClose} testId="rule-dialog">
      <form
        className="form"
        onSubmit={(event) => {
          event.preventDefault()
          setBusy(true)
          void onSave(rule).then((ok) => (ok ? onClose() : setBusy(false)))
        }}
        data-testid="rule-form"
      >
        <h2>{team.name}</h2>
        <RuleField overview={overview} rule={rule} onChange={setRule} />
        <FormFoot
          outcome={
            rule
              ? 'Qui entre par la règle lit tout l’historique des canaux ouverts. Les personnes ajoutées à la main restent.'
              : 'Les membres actuels restent. Vous gérez ensuite la liste vous-même.'
          }
          submit="Enregistrer"
          busy={busy}
          missing={
            !ruleReady(rule)
              ? 'Choisissez au moins un pôle.'
              : same && "Rien n'a changé : choisissez une autre règle, ou annulez."
          }
          testId="rule-save"
        >
          <button type="button" className="button secondary" onClick={onClose}>
            Annuler
          </button>
        </FormFoot>
      </form>
    </Dialog>
  )
}

/** Cas exceptionnel : le « pourquoi » part au journal d'audit et ne s'affiche pas ici. */
export function ExcludeForm({
  name,
  onSave,
  onClose,
}: {
  name: string
  onSave: (reason: string) => Promise<boolean>
  onClose: () => void
}) {
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    void onSave(reason.trim()).then((ok) => (ok ? onClose() : setBusy(false)))
  }
  return (
    <Dialog label={`Exclure ${name}`} onClose={onClose} testId="exclude-dialog">
      <form className="form" onSubmit={submit} data-testid="exclude-form">
        <h2>Exclure {name}</h2>
        <p>Pour un cas grave et exceptionnel. Le blocage du compte reste la voie normale.</p>
        <label>
          Pourquoi ?
          <textarea
            required
            minLength={3}
            maxLength={500}
            rows={3}
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            data-first
          />
          <small>Gardé au journal d'audit. N'y mettez aucune donnée personnelle inutile.</small>
        </label>
        <FormFoot
          outcome="La personne sort tout de suite de l'équipe et de ses canaux privés, jusqu'à ce que la direction la réintègre."
          submit="Exclure"
          busy={busy}
          missing={reason.trim().length < 3 && 'Dites pourquoi, en quelques mots.'}
          testId="exclude-save"
        >
          <button type="button" className="button secondary" onClick={onClose}>
            Annuler
          </button>
        </FormFoot>
      </form>
    </Dialog>
  )
}

/** Personnes exclues, pour la direction seulement. `mark` change après chaque geste. */
export function Exclusions({
  team,
  mark,
  nameOf,
  run,
}: {
  team: Team
  mark: string
  nameOf: (id: string) => string
  run: (action: () => Promise<unknown>) => Promise<boolean>
}) {
  const [found, setFound] = useState<Exclusion[]>([])
  const [failure, setFailure] = useState<string | null>(null)
  useEffect(() => {
    let current = true
    fetchExclusions(team.id).then(
      (list) => current && setFound(list.exclusions),
      (error: unknown) => current && setFailure(failureOf(error)),
    )
    return () => {
      current = false
    }
  }, [team.id, mark])
  if (failure)
    return (
      <p className="notice" role="alert">
        {failure}
      </p>
    )
  if (found.length === 0) return null
  return (
    <section data-testid="exclusions">
      <h3>Exclus par la direction · {found.length}</h3>
      <ul className="participants">
        {found.map((e) => (
          <li key={e.person_id}>
            <span>
              {nameOf(e.person_id)}
              <small className="person-status">Par {nameOf(e.excluded_by)}</small>
            </span>
            <button
              type="button"
              onClick={() =>
                void run(() => readmitMember(team.id, e.person_id)).then(
                  (ok) => ok && setFound(found.filter((x) => x !== e)),
                )
              }
              data-testid="readmit"
            >
              Réintégrer
              <span className="sr-only"> {nameOf(e.person_id)}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}
