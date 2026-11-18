// Menu filtré par les permissions de la personne (SPEC §4.8, ticket #15) : une entrée n'apparaît
// que si la permission qu'elle exige figure dans « Mon compte ». Le serveur reste seul juge :
// une route cachée ici est de toute façon refusée par l'API sans la permission.

type MenuEntry = { path: string; label: string; permission: string; testId: string }

export const MENU: readonly MenuEntry[] = [
  { path: '/guide', label: "Mode d'emploi", permission: 'own_account.read', testId: 'menu-guide' },
  { path: '/account', label: 'Mon compte', permission: 'own_account.read', testId: 'menu-account' },
  {
    path: '/directory',
    label: 'Annuaire et organigramme',
    permission: 'directory.read',
    testId: 'menu-directory',
  },
  {
    path: '/capital',
    label: 'Capital',
    permission: 'capital.read_own',
    testId: 'menu-capital',
  },
  {
    path: '/fiche',
    label: "Ma fiche d'actionnaire",
    permission: 'capital.read_own',
    testId: 'menu-sheet',
  },
  {
    path: '/programmes',
    label: 'Programmes et levées',
    permission: 'capital.read_own',
    testId: 'menu-programs',
  },
  {
    path: '/prets',
    label: "Prêts à l'entreprise",
    permission: 'capital.read_own',
    testId: 'menu-loans',
  },
  {
    path: '/dividendes',
    label: 'Dividendes',
    permission: 'capital.read_own',
    testId: 'menu-dividends',
  },
  {
    path: '/statuts',
    label: 'Paramètres statutaires',
    permission: 'capital.read',
    testId: 'menu-statutes',
  },
  {
    path: '/objectifs',
    label: 'Objectifs',
    permission: 'objectives.use',
    testId: 'menu-objectives',
  },
  {
    path: '/signatures',
    label: 'Signatures',
    permission: 'signatures.use',
    testId: 'menu-signatures',
  },
  {
    path: '/coffre-fort',
    label: 'Coffre-fort',
    permission: 'vault.use',
    testId: 'menu-vault',
  },
  {
    path: '/patrimoine',
    label: 'Patrimoine',
    permission: 'assets.use',
    testId: 'menu-assets',
  },
  {
    path: '/rapport-mensuel',
    label: 'Rapport mensuel',
    permission: 'monthly_report.read',
    testId: 'menu-monthly',
  },
  {
    path: '/reglages',
    label: 'Réglages',
    permission: 'settings.read',
    testId: 'menu-settings',
  },
  {
    path: '/expenses',
    label: 'Dépenses',
    permission: 'expenses.read',
    testId: 'menu-expenses',
  },
  {
    path: '/expenses',
    label: 'Dépenses (totaux)',
    permission: 'expenses.summary',
    testId: 'menu-expenses-summary',
  },
  {
    path: '/budgets',
    label: 'Budgets des pôles',
    permission: 'budgets.read',
    testId: 'menu-budgets',
  },
  {
    path: '/engagements',
    label: 'Engagements récurrents',
    permission: 'commitments.list',
    testId: 'menu-commitments',
  },
  {
    path: '/revenues',
    label: 'Recettes',
    permission: 'revenues.read',
    testId: 'menu-revenues',
  },
  {
    path: '/decisions',
    label: 'Décisions',
    permission: 'decisions.read',
    testId: 'menu-decisions',
  },
  {
    path: '/files',
    label: 'Mes justificatifs',
    permission: 'files.read_own',
    testId: 'menu-files',
  },
  {
    path: '/departments',
    label: 'Pôles',
    permission: 'departments.manage',
    testId: 'menu-departments',
  },
]

export function visibleEntries(permissions: readonly string[]): MenuEntry[] {
  return MENU.filter((entry) => permissions.includes(entry.permission))
}
