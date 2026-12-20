// Menu filtré par les permissions de la personne (SPEC §4.8, ticket #15) : une entrée n'apparaît
// que si la permission qu'elle exige figure dans « Mon compte ». Le serveur reste seul juge :
// une route cachée ici est de toute façon refusée par l'API sans la permission.

// Rubriques du menu. Une rubrique d'une seule entrée devient un lien direct. « personal » (mode
// d'emploi, mon compte) se place en bas du menu.
type MenuGroupId =
  | 'capital'
  | 'finances'
  | 'expenses'
  | 'documents'
  | 'signatures'
  | 'company'
  | 'directory'
  | 'settings'
  | 'personal'

export type MenuEntry = {
  path: string
  label: string
  group: MenuGroupId
  permission: string
  testId: string
}

export const GROUPS: readonly { id: Exclude<MenuGroupId, 'personal'>; label: string }[] = [
  { id: 'capital', label: 'Capital' },
  { id: 'finances', label: 'Finances' },
  { id: 'expenses', label: 'Dépenses' },
  { id: 'documents', label: 'Documents' },
  { id: 'signatures', label: 'Signatures' },
  { id: 'company', label: "Vie de l'entreprise" },
  { id: 'directory', label: 'Annuaire et pôles' },
  { id: 'settings', label: 'Réglages' },
]

export const MENU: readonly MenuEntry[] = [
  {
    path: '/capital',
    label: 'Répartition et registre',
    group: 'capital',
    permission: 'capital.read_own',
    testId: 'menu-capital',
  },
  {
    path: '/fiche',
    label: "Ma fiche d'associé",
    group: 'capital',
    permission: 'capital.read_own',
    testId: 'menu-sheet',
  },
  {
    path: '/programmes',
    label: 'Programmes et levées',
    group: 'capital',
    permission: 'capital.read_own',
    testId: 'menu-programs',
  },
  {
    path: '/prets',
    label: "Prêts à l'entreprise",
    group: 'capital',
    permission: 'capital.read_own',
    testId: 'menu-loans',
  },
  {
    path: '/dividendes',
    label: 'Dividendes',
    group: 'capital',
    permission: 'capital.read_own',
    testId: 'menu-dividends',
  },
  {
    path: '/statuts',
    label: 'Paramètres statutaires',
    group: 'capital',
    permission: 'capital.read',
    testId: 'menu-statutes',
  },
  {
    path: '/expenses',
    label: 'Dépenses',
    group: 'expenses',
    permission: 'expenses.read',
    testId: 'menu-expenses',
  },
  {
    path: '/expenses',
    label: 'Dépenses (totaux)',
    group: 'expenses',
    permission: 'expenses.summary',
    testId: 'menu-expenses-summary',
  },
  {
    path: '/revenues',
    label: 'Recettes',
    group: 'finances',
    permission: 'revenues.read',
    testId: 'menu-revenues',
  },
  {
    path: '/budgets',
    label: 'Budgets des pôles',
    group: 'finances',
    permission: 'budgets.read',
    testId: 'menu-budgets',
  },
  {
    path: '/engagements',
    label: 'Engagements récurrents',
    group: 'finances',
    permission: 'commitments.list',
    testId: 'menu-commitments',
  },
  {
    path: '/paie',
    label: 'Paie',
    group: 'finances',
    permission: 'payroll.manage',
    testId: 'menu-payroll',
  },
  {
    path: '/rapport-mensuel',
    label: 'Rapport mensuel',
    group: 'finances',
    permission: 'monthly_report.read',
    testId: 'menu-monthly',
  },
  {
    path: '/fiches-de-paie',
    label: 'Mes fiches de paie',
    group: 'personal',
    permission: 'payslips.read_own',
    testId: 'menu-payslips',
  },
  {
    path: '/files',
    label: 'Mes fichiers envoyés',
    group: 'personal',
    permission: 'files.read_own',
    testId: 'menu-files',
  },
  {
    path: '/decisions',
    label: 'Décisions',
    group: 'company',
    permission: 'decisions.read',
    testId: 'menu-decisions',
  },
  {
    path: '/objectifs',
    label: 'Objectifs',
    group: 'company',
    permission: 'objectives.use',
    testId: 'menu-objectives',
  },
  {
    path: '/signatures',
    label: 'Signatures',
    group: 'signatures',
    permission: 'signatures.use',
    testId: 'menu-signatures',
  },
  {
    path: '/coffre-fort',
    label: 'Documents',
    group: 'documents',
    permission: 'vault.use',
    testId: 'menu-vault',
  },
  {
    path: '/modeles',
    label: 'Modèles',
    group: 'documents',
    permission: 'templates.use',
    testId: 'menu-templates',
  },
  {
    path: '/patrimoine',
    label: 'Patrimoine',
    group: 'company',
    permission: 'assets.use',
    testId: 'menu-assets',
  },
  {
    path: '/directory',
    label: 'Annuaire et organigramme',
    group: 'directory',
    permission: 'directory.read',
    testId: 'menu-directory',
  },
  {
    path: '/departments',
    label: 'Pôles',
    group: 'directory',
    permission: 'departments.manage',
    testId: 'menu-departments',
  },
  {
    path: '/reglages',
    label: 'Réglages',
    group: 'settings',
    permission: 'settings.read',
    testId: 'menu-settings',
  },
  {
    path: '/guide',
    label: "Mode d'emploi",
    group: 'personal',
    permission: 'own_account.read',
    testId: 'menu-guide',
  },
  {
    path: '/account',
    label: 'Mon compte',
    group: 'personal',
    permission: 'own_account.read',
    testId: 'menu-account',
  },
]

type Reader = { permissions: readonly string[]; capacities: readonly string[] }

/** « Ma fiche d'associé » n'a de sens que pour un associé : la finance lit le capital sans en
 * détenir. */
export function visibleEntries({ permissions, capacities }: Reader): MenuEntry[] {
  return MENU.filter(
    (entry) =>
      permissions.includes(entry.permission) && (entry.path !== '/fiche' || capacities.length > 0),
  )
}
