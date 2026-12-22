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
  transfer_between_shareholders: 'Cession entre associés',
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
  in_kind_valuation: 'Valorisation des apports en nature',
  ordinary_decision_majority: 'Décisions ordinaires : majorité des actions (%)',
  extraordinary_decision_majority: 'Décisions extraordinaires : majorité (%)',
  extraordinary_quorum_first_call: 'Décisions extraordinaires : quorum, 1re convocation (%)',
  extraordinary_quorum_second_call: 'Décisions extraordinaires : quorum, 2e convocation (%)',
  initial_payment_minimum: 'Libération minimale à la souscription (%)',
  payment_deadline_years: 'Délai pour libérer le solde (années)',
  guarantee_approval_majority: 'Caution ou aval de la société : agrément (% des actions)',
  heirs_opposition_days: 'Héritiers : délai d’opposition du Président (jours)',
  non_compete_years: 'Non-concurrence après la sortie (années)',
  pact_duration_years: 'Durée du pacte d’associés (années)',
}

export const CHOICE_LABELS: Record<string, string> = {
  free: 'Libre',
  approval: 'Soumise à agrément',
  required: 'Obligatoire',
  optional: 'Facultative',
  total: 'Totale',
  proportional: 'Proportionnelle',
  total_and_proportional: 'Totale si tout est cédé, proportionnelle sinon',
  unanimity: 'Unanimité',
  two_thirds: 'Majorité des deux tiers',
  simple_majority: 'Majorité simple',
  pro_rata_shares: 'Au prorata des actions',
  pro_rata_paid_capital: 'Au prorata du capital libéré',
  abstention: 'Abstention',
  against: 'Vote contre',
  unanimous_agreement: 'Accord unanime des associés',
  contribution_auditor: 'Rapport du commissaire aux apports',
  independent_expert: 'Expertise indépendante',
  invoice_or_quote: 'Facture ou devis',
  finance_president: 'La finance et le Président',
  department_heads: 'La finance, le Président et les responsables de pôle (leur pôle)',
  everyone_declares: 'Tout le monde déclare ; la finance ou le Président confirment',
}

// Réglages courants (SPEC §7.2) : libellés et unités.
// Réglages courants par thème (SPEC §7.2) : le libellé, et ce que le réglage change.
export const SETTING_GROUPS: {
  id: string
  title: string
  settings: Record<string, [string, string]>
}[] = [
  {
    id: 'depenses',
    title: 'Dépenses',
    settings: {
      expense_double_validation_xaf: [
        'Seuil de double validation',
        'Au-dessus, une seconde personne valide la dépense.',
      ],
      expense_receipt_author_days: [
        "Justificatif manquant : rappel à l'auteur",
        'Nombre de jours avant le premier mail.',
      ],
      expense_receipt_validator_days: [
        'Justificatif manquant : rappel au valideur',
        'Doit venir après le rappel à l’auteur.',
      ],
      expense_shareholder_detail_xaf: [
        'Détail montré aux associés extérieurs',
        'Au-dessus de ce montant, ils voient le détail ; en dessous, seulement les totaux.',
      ],
      payment_requires_receipt: [
        'Pas de paiement sans justificatif',
        'Une dépense ne se marque payée que si une pièce est jointe.',
      ],
    },
  },
  {
    id: 'finances',
    title: 'Engagements, prêts et clôture',
    settings: {
      commitment_lead_days: [
        "Dépense d'un engagement créée à l'avance",
        "Nombre de jours avant l'échéance.",
      ],
      loan_interest_needs_president: [
        "Intérêts d'un prêt validés par le Président",
        'Sinon, le choix de la finance suffit.',
      ],
      closing_lag_months: ["Clôture d'un mois", '1 : le mois se ferme à la fin du mois suivant.'],
    },
  },
  {
    id: 'signature',
    title: 'Signature',
    settings: {
      signature_max_days: ["Durée maximale d'une demande", 'Ensuite, la demande expire.'],
      signature_reminder_days: [
        'Relance avant la fin',
        "Nombre de jours avant l'échéance, pour qui n'a pas signé.",
      ],
      signature_otp_minutes: [
        'Validité du code envoyé par mail',
        'Pour les signataires extérieurs.',
      ],
      signature_otp_attempts: ['Essais permis pour le code', 'Ensuite, il faut un nouveau code.'],
    },
  },
  {
    id: 'entreprise',
    title: 'Entreprise et arrivées',
    settings: {
      company_name: ['Nom de la société', 'Repris dans les actes remplis par Jini.'],
      company_address: ['Siège de la société', 'Repris dans les actes remplis par Jini.'],
      company_rccm: ['Numéro RCCM', 'Repris dans les actes remplis par Jini.'],
      signup_link_days: ["Durée d'un lien d'inscription", 'Ensuite, il faut un nouveau lien.'],
    },
  },
  {
    id: 'documents',
    title: 'Documents, fichiers et patrimoine',
    settings: {
      vault_expiry_alert_days: [
        "Alerte avant l'échéance d'un document",
        'Nombre de jours avant la date de fin.',
      ],
      file_max_mb: ["Taille maximale d'un fichier", 'Pour tous les fichiers envoyés dans Jini.'],
      asset_managers: ['Qui gère les biens', 'Qui enregistre, attribue et change leur état.'],
    },
  },
  {
    id: 'signalements',
    title: 'Signalements et données personnelles',
    settings: {
      capital_report_window_days: [
        'Délai pour signaler une ligne du capital',
        'Après son entrée en vigueur.',
      ],
      report_reminder_days: ['Signalement sans réponse : rappel', 'Nombre de jours d’attente.'],
      report_escalation_days: [
        'Signalement sans réponse : remontée',
        'Il passe alors au registre des décisions.',
      ],
      privacy_contact_email: [
        'Adresse pour les données personnelles',
        "Affichée dans la notice d'information.",
      ],
    },
  },
]

const SETTINGS = Object.assign({}, ...SETTING_GROUPS.map((g) => g.settings)) as Record<
  string,
  [string, string]
>

export function settingLabel(key: string): string {
  return SETTINGS[key]?.[0] ?? key
}

export function settingHelp(key: string): string | undefined {
  return SETTINGS[key]?.[1]
}

export function settingValue(kind: string, value: string | null): string {
  if (value === null) return 'À définir'
  if (kind === 'xaf') return `${new Intl.NumberFormat('fr-FR').format(Number(value))} XAF`
  if (kind === 'days') return `${value} jours`
  if (kind === 'megabytes') return `${value} Mo`
  if (kind === 'yes_no') return value === '1' ? 'Oui' : 'Non'
  if (kind === 'months') return `${value} mois`
  if (kind === 'minutes') return `${value} minutes`
  if (kind === 'choice') return CHOICE_LABELS[value] ?? value
  return value
}

export const INTEREST_LABELS: Record<string, string> = {
  none: 'Aucun intérêt calculé',
  simple: 'Intérêts simples',
  compound: 'Intérêts composés (capitalisés chaque mois)',
  '30_360': 'mois de 30 jours',
  actual_365: 'jours réels sur 365',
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

// Patrimoine (SPEC §6.E, GLOSSARY.md) : états, origines, statut de la fiche.
export const ASSET_LABELS: Record<string, string> = {
  new: 'Neuf',
  good: 'Bon état',
  needs_repair: 'À réparer',
  out_of_service: 'Hors service',
  sold: 'Vendu',
  purchase: 'Achat',
  donation: 'Don',
  in_kind_contribution: 'Apport en nature',
  pending: 'En attente',
  confirmed: 'Confirmé',
  cancelled: 'Annulé',
}

// Objectifs (SPEC §6.G, GLOSSARY.md) : statut, priorité, confidentialité.
export const OBJECTIVE_LABELS: Record<string, string> = {
  to_do: 'À faire',
  in_progress: 'En cours',
  blocked: 'Bloqué',
  achieved: 'Atteint',
  abandoned: 'Abandonné',
  low: 'Priorité basse',
  medium: 'Priorité moyenne',
  high: 'Priorité haute',
  urgent: 'Urgent',
  all: 'Visible de tous',
  management_and_shareholders: 'Direction et associés',
  founders: 'Fondateurs seulement',
}

// Coffre-fort (§6.F) : catégories, niveaux de confidentialité, échéances.
export const VAULT_LABELS: Record<string, string> = {
  statutes: 'Statuts',
  shareholders_agreement: 'Pacte d’associés',
  rccm: 'RCCM',
  contract: 'Contrat',
  insurance: 'Assurance',
  official_id: 'Pièce d’identité',
  employment_contract: 'Contrat de travail',
  other: 'Autre',
  all: 'Tout le monde',
  management_and_shareholders: 'Direction et associés',
  management: 'Direction et fondateurs',
  founders: 'Fondateurs',
  audience: 'Public choisi',
  president: 'Président',
  general_manager: 'Directeur général',
  finance: 'Finance',
  department_head: 'Responsables de pôle',
  employee: 'Employés',
  founder: 'Fondateurs',
  external_shareholder: 'Associés',
  none: 'Sans échéance',
  valid: 'En vigueur',
  expiring: 'Échéance proche',
  expired: 'Échu',
}

// Circuits réglables : circuits et rôles mobilisables.
export const CIRCUIT_LABELS: Record<string, string> = {
  expense: 'Dépenses',
  capital: 'Mouvements de capital',
  department_head: 'Responsable du pôle',
  finance: 'Finance',
  president: 'Président',
  general_manager: 'Directeur général',
  founder: 'Fondateur',
}

// Droits que l'on peut accorder ou retirer à un rôle par décision (porteur, 18/11/2026).
export const PERMISSION_LABELS: Record<string, string> = {
  'decisions.read': 'Lire le registre des décisions',
  'decisions.record': 'Inscrire une décision',
  'employees.register': 'Inscrire un employé',
  'departments.manage': 'Gérer les pôles',
  'capital.read_own': 'Voir sa part du capital',
  'capital.read': 'Voir le registre du capital',
  'capital.propose': 'Proposer un mouvement de capital',
  'capital.validate': 'Valider un mouvement de capital',
  'capital.oppose': "S'opposer à un mouvement de capital",
  'shareholders.register': 'Inscrire un associé',
  'revenues.read': 'Voir les recettes',
  'revenues.record': 'Saisir les recettes',
  'expenses.summary': 'Voir le résumé des dépenses',
  'expenses.read': 'Voir des dépenses',
  'expenses.submit': 'Saisir ses dépenses',
  'expenses.validate': 'Valider des dépenses',
  'expenses.read_all': 'Voir toutes les dépenses',
  'expenses.categories_manage': 'Gérer les catégories de dépenses',
  'expenses.pay': 'Payer les dépenses',
  'payout.own': 'Saisir son moyen de remboursement',
  'payout.read': 'Voir les moyens de remboursement',
  'commitments.list': 'Voir ses engagements',
  'commitments.read_all': 'Voir tous les engagements',
  'commitments.manage': 'Gérer les engagements',
  'budgets.read': 'Voir les budgets de ses pôles',
  'budgets.read_all': 'Voir tous les budgets',
  'budgets.manage': 'Fixer les budgets',
  'loans.read': 'Voir les prêts',
  'loans.manage': 'Gérer les prêts',
  'loans.interest_review': 'Valider la méthode d’intérêts',
  'capital.programs_manage': 'Gérer les programmes et levées',
  'capital.export': 'Exporter le registre',
  'settings.read': 'Voir les réglages',
  'settings.manage': 'Changer les réglages',
  'monthly_report.read': 'Voir le rapport mensuel',
  'people.offboard': 'Clore le compte d’un départ',
  'payroll.mass_read': 'Voir la masse salariale',
  'partners.use': 'Suivre les partenaires',
  'factor_resets.use': 'Réinitialiser les facteurs d’une personne (identité confirmée)',
}

// Partenaires (§6.I) : statuts d'une fiche.
export const PARTNER_LABELS: Record<string, string> = {
  targeted: 'Ciblé',
  in_discussion: 'En discussion',
  to_sign: 'À signer',
  signed: 'Signé',
  ended: 'Terminé',
}

// Signature électronique (§6.H) : états d'une demande et d'un signataire.
export const SIGNATURE_LABELS: Record<string, string> = {
  in_progress: 'En cours',
  completed: 'Signé par tous',
  declined: 'Refusée',
  cancelled: 'Annulée',
  expired: 'Expirée',
  waiting: 'En attente de son tour',
  to_sign: 'À signer',
  signed: 'Signé',
}

// Registre des décisions (SPEC §6.G) : forme de la décision, et ce à quoi elle se rattache.
export const DECISION_FORMS: Record<string, string> = {
  assembly: 'Assemblée',
  written_consultation: 'Consultation écrite',
  unanimous_act: 'Acte signé par tous les associés',
  president: 'Décision du Président',
}
export const DECISION_LINKS: Record<string, string> = {
  objective: 'Objectif',
  asset: 'Bien',
  signature_request: 'Signature',
  vault_document: 'Document',
}

// Mouvements du capital (SPEC §6.B).
export const MOVEMENT_TYPES: Record<string, string> = {
  subscription: 'Souscription',
  capital_payment: 'Versement (libération)',
  share_transfer: 'Cession',
  cash_contribution: 'Apport en numéraire',
  in_kind_contribution: 'Apport en nature',
  correction: 'Correction',
}
export const MOVEMENT_STATUS: Record<string, string> = {
  proposed: 'À valider',
  validated: "En délai d'opposition",
  suspended: 'Suspendu',
  rejected: 'Refusé',
  effective: 'Effectif',
  cancelled: 'Annulé',
}
