// Libellés affichés des fonctions et qualités (GLOSSARY.md). Une valeur inconnue s'affiche telle
// quelle plutôt que de disparaître.

const FUNCTION_LABELS: Record<string, string> = {
  president: 'Président',
  general_manager: 'Directeur général',
  finance: 'Finance',
  department_head: 'Responsable de pôle',
  employee: 'Employé',
  tech_admin: 'Administrateur technique',
  hr: 'Ressources humaines',
}

const CAPACITY_LABELS: Record<string, string> = {
  founder: 'Fondateur',
  external_shareholder: 'Associé extérieur',
}

export function functionLabel(fn: string): string {
  return FUNCTION_LABELS[fn] ?? fn
}

export function capacityLabel(capacity: string): string {
  return CAPACITY_LABELS[capacity] ?? capacity
}

// Paramètres statutaires (SPEC §7.1) : libellés des clés et des choix.
export const STATUTE_LABELS: Record<string, string> = {
  principal_founder_status: 'Statut de « Fondateur principal »',
  share_categories: "Catégories ou attributs d'actions",
  inalienability_end: "Fin de la période d'inaliénabilité",
  transfer_between_shareholders: 'Cession entre actionnaires',
  third_party_approval_majority: "Majorité d'agrément pour une cession à un tiers (%)",
  buyer_joins_pact: "Adhésion de l'acquéreur au pacte",
  preemption_order: 'Ordre de priorité de la préemption',
  preemption_days: 'Délai de préemption (jours)',
  tag_along: 'Sortie conjointe',
  drag_along_threshold: 'Seuil de sortie forcée (%)',
  capital_increase_rule: "Règle de décision pour l'augmentation de capital",
  legal_reserve_rate: 'Réserve légale : taux (% du bénéfice)',
  legal_reserve_cap: 'Réserve légale : plafond (% du capital social)',
  dividend_rule: 'Règle de répartition des dividendes',
  written_consultation_min_days: 'Consultation écrite : délai minimal (jours)',
  written_consultation_no_answer: 'Consultation écrite : règle de non-réponse',
  president_election: 'Élection du Président',
  president_term_years: 'Durée du mandat du Président (années)',
  founders_objection_days: "Délai d'opposition des fondateurs (jours)",
}

export const CHOICE_LABELS: Record<string, string> = {
  free: 'Libre',
  approval: 'Soumise à agrément',
  required: 'Obligatoire',
  optional: 'Facultative',
  total: 'Totale',
  proportional: 'Proportionnelle',
  unanimity: 'Unanimité',
  two_thirds: 'Majorité des deux tiers',
  simple_majority: 'Majorité simple',
  pro_rata_shares: 'Au prorata des actions',
  pro_rata_paid_capital: 'Au prorata du capital libéré',
  abstention: 'Abstention',
  against: 'Vote contre',
}

export const CIRCUIT_STATUS_LABELS: Record<string, string> = {
  proposed: 'Proposé, à valider',
  rejected: 'Refusé',
  validated: "Validé, délai d'opposition en cours",
  suspended: 'Suspendu par une opposition',
  cancelled: 'Annulé',
  effective: 'En vigueur',
}

export function statuteLabel(key: string): string {
  return STATUTE_LABELS[key] ?? key
}

export function choiceLabel(value: string): string {
  return CHOICE_LABELS[value] ?? value
}

const DATE = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'long' })

export function formatValue(parameter: { kind: string }, value: string): string {
  switch (parameter.kind) {
    case 'percent':
      return `${value.replace('.', ',')} %`
    case 'days':
      return `${value} jours`
    case 'years':
      return `${value} ans`
    case 'date':
      return DATE.format(new Date(`${value}T12:00:00`))
    case 'choice':
      return choiceLabel(value)
    default:
      return value
  }
}

// Couleur secondaire d'un état du circuit : vert en vigueur, orange en attente, rouge refusé.
export function circuitTone(status: string): 'ok' | 'attente' | 'ko' {
  if (status === 'effective') return 'ok'
  if (status === 'rejected' || status === 'cancelled' || status === 'suspended') return 'ko'
  return 'attente'
}
