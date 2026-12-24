import type { Overview, Rule, RuleKind, Team } from './api'

export const RULE_LABELS: Record<RuleKind, string> = {
  everyone: 'Tout le monde dans Jini',
  employees: 'Tous les employés',
  shareholders: 'Tous les associés',
  departments: 'Un ou plusieurs pôles',
}
/** « Tous les employés », « Pôles : Opérations, Commercial ». */
export function ruleLabel(rule: NonNullable<Team['rule']>): string {
  if (rule.kind !== 'departments') return RULE_LABELS[rule.kind]
  const names = rule.departments.map((d) => d.name).join(', ')
  return `${rule.departments.length > 1 ? 'Pôles' : 'Pôle'} : ${names}`
}

/** Les personnes que la règle place déjà : inutile de les ajouter à la main. */
export function coveredBy(rule: Rule | null, overview: Overview): ReadonlySet<string> {
  if (!rule) return new Set()
  const keys = rule.kind === 'departments' ? rule.departments : [rule.kind]
  return new Set(keys.flatMap((key) => overview.rule_covers[key] ?? []))
}

export const ruleReady = (rule: Rule | null) =>
  rule === null || rule.kind !== 'departments' || rule.departments.length > 0
