// Menu filtré par les permissions de la personne (SPEC §4.8, ticket #15) : une entrée n'apparaît
// que si la permission qu'elle exige figure dans « Mon compte ». Le serveur reste seul juge :
// une route cachée ici est de toute façon refusée par l'API sans la permission.
//
// Navigation (porteur, 18/11/2026 : « comme sur Cloudflare, une barre sur le côté et des
// propositions en haut ») : entrées groupées par domaine, chacune avec son icône ; raccourcis
// d'action dans la barre du haut.

export type MenuEntry = {
  path: string
  label: string
  permission: string
  testId: string
  group: string
  icon: string
}

export const GROUPS = [
  'Pilotage',
  'Capital',
  'Finances',
  'Patrimoine et documents',
  'Équipe',
  'Aide et compte',
] as const

export const MENU: readonly MenuEntry[] = [
  {
    path: '/objectifs',
    label: 'Objectifs',
    permission: 'objectives.use',
    testId: 'menu-objectives',
    group: 'Pilotage',
    icon: 'target',
  },
  {
    path: '/decisions',
    label: 'Décisions',
    permission: 'decisions.read',
    testId: 'menu-decisions',
    group: 'Pilotage',
    icon: 'gavel',
  },
  {
    path: '/rapport-mensuel',
    label: 'Rapport mensuel',
    permission: 'monthly_report.read',
    testId: 'menu-monthly',
    group: 'Pilotage',
    icon: 'report',
  },
  {
    path: '/capital',
    label: 'Capital',
    permission: 'capital.read_own',
    testId: 'menu-capital',
    group: 'Capital',
    icon: 'pie',
  },
  {
    path: '/fiche',
    label: "Ma fiche d'actionnaire",
    permission: 'capital.read_own',
    testId: 'menu-sheet',
    group: 'Capital',
    icon: 'idcard',
  },
  {
    path: '/programmes',
    label: 'Programmes et levées',
    permission: 'capital.read_own',
    testId: 'menu-programs',
    group: 'Capital',
    icon: 'rocket',
  },
  {
    path: '/prets',
    label: "Prêts à l'entreprise",
    permission: 'capital.read_own',
    testId: 'menu-loans',
    group: 'Capital',
    icon: 'handcoins',
  },
  {
    path: '/dividendes',
    label: 'Dividendes',
    permission: 'capital.read_own',
    testId: 'menu-dividends',
    group: 'Capital',
    icon: 'coins',
  },
  {
    path: '/statuts',
    label: 'Paramètres statutaires',
    permission: 'capital.read',
    testId: 'menu-statutes',
    group: 'Capital',
    icon: 'scale',
  },
  {
    path: '/expenses',
    label: 'Dépenses',
    permission: 'expenses.read',
    testId: 'menu-expenses',
    group: 'Finances',
    icon: 'wallet',
  },
  {
    path: '/expenses',
    label: 'Dépenses (totaux)',
    permission: 'expenses.summary',
    testId: 'menu-expenses-summary',
    group: 'Finances',
    icon: 'wallet',
  },
  {
    path: '/budgets',
    label: 'Budgets des pôles',
    permission: 'budgets.read',
    testId: 'menu-budgets',
    group: 'Finances',
    icon: 'budget',
  },
  {
    path: '/revenues',
    label: 'Recettes',
    permission: 'revenues.read',
    testId: 'menu-revenues',
    group: 'Finances',
    icon: 'trend',
  },
  {
    path: '/engagements',
    label: 'Engagements récurrents',
    permission: 'commitments.list',
    testId: 'menu-commitments',
    group: 'Finances',
    icon: 'repeat',
  },
  {
    path: '/files',
    label: 'Mes justificatifs',
    permission: 'files.read_own',
    testId: 'menu-files',
    group: 'Finances',
    icon: 'receipt',
  },
  {
    path: '/patrimoine',
    label: 'Patrimoine',
    permission: 'assets.use',
    testId: 'menu-assets',
    group: 'Patrimoine et documents',
    icon: 'building',
  },
  {
    path: '/coffre-fort',
    label: 'Coffre-fort',
    permission: 'vault.use',
    testId: 'menu-vault',
    group: 'Patrimoine et documents',
    icon: 'vault',
  },
  {
    path: '/signatures',
    label: 'Signatures',
    permission: 'signatures.use',
    testId: 'menu-signatures',
    group: 'Patrimoine et documents',
    icon: 'pen',
  },
  {
    path: '/directory',
    label: 'Annuaire et organigramme',
    permission: 'directory.read',
    testId: 'menu-directory',
    group: 'Équipe',
    icon: 'network',
  },
  {
    path: '/departments',
    label: 'Pôles',
    permission: 'departments.manage',
    testId: 'menu-departments',
    group: 'Équipe',
    icon: 'users',
  },
  {
    path: '/guide',
    label: "Mode d'emploi",
    permission: 'own_account.read',
    testId: 'menu-guide',
    group: 'Aide et compte',
    icon: 'book',
  },
  {
    path: '/account',
    label: 'Mon compte',
    permission: 'own_account.read',
    testId: 'menu-account',
    group: 'Aide et compte',
    icon: 'user',
  },
  {
    path: '/reglages',
    label: 'Réglages',
    permission: 'settings.read',
    testId: 'menu-settings',
    group: 'Aide et compte',
    icon: 'settings',
  },
]

export function visibleEntries(permissions: readonly string[]): MenuEntry[] {
  // Une même page n'apparaît qu'une fois (ex. « Dépenses » et « Dépenses (totaux) »).
  const seen = new Set<string>()
  return MENU.filter((entry) => {
    if (!permissions.includes(entry.permission) || seen.has(entry.path)) return false
    seen.add(entry.path)
    return true
  })
}

// Raccourcis d'action de la barre du haut (« + Créer »), selon les permissions.
export type QuickAction = { label: string; path: string; permission: string; icon: string }

export const QUICK_ACTIONS: readonly QuickAction[] = [
  { label: 'Nouvelle dépense', path: '/expenses', permission: 'expenses.submit', icon: 'wallet' },
  {
    label: 'Envoyer un document à signer',
    path: '/signatures',
    permission: 'signatures.send',
    icon: 'pen',
  },
  {
    label: 'Proposer un mouvement de capital',
    path: '/capital',
    permission: 'capital.propose',
    icon: 'pie',
  },
  {
    label: 'Enregistrer une décision',
    path: '/decisions',
    permission: 'decisions.record',
    icon: 'gavel',
  },
  {
    label: 'Enregistrer une recette',
    path: '/revenues',
    permission: 'revenues.record',
    icon: 'trend',
  },
  { label: 'Déposer au coffre-fort', path: '/coffre-fort', permission: 'vault.use', icon: 'vault' },
]

export function quickActions(permissions: readonly string[]): QuickAction[] {
  return QUICK_ACTIONS.filter((a) => permissions.includes(a.permission))
}
