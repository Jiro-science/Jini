import type { Rule, RuleKind, Team } from './api'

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
  return `${rule.departments.length > 1 ? 'Pôles' : 'Pôle'} : ${names}`
}

export const ruleReady = (rule: Rule | null) =>
  rule === null || rule.kind !== 'departments' || rule.departments.length > 0
