// Menu filtré par les permissions de la personne (SPEC §4.8, ticket #15) : une entrée n'apparaît
// que si la permission qu'elle exige figure dans « Mon compte ». Le serveur reste seul juge :
// une route cachée ici est de toute façon refusée par l'API sans la permission.

// Rubriques du menu. Une rubrique d'une seule entrée devient un lien direct. « personal » (mode
// d'emploi, mon compte) se place en bas du menu.
type MenuGroupId =
  | 'messages'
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
  /** Ouvre la même page, en plus réduit. */
  or?: string
  testId: string
  // Page trouvée par la recherche et depuis « Mon compte », mais pas dans le menu.
  aside?: boolean
}

type Part = 'daily' | 'money' | 'company'

/** Les parties du menu (porteur, 23/12/2026) ; « Moi » reste à part, toujours visible. */
export const PARTS: readonly { id: Part; label: string }[] = [
  { id: 'daily', label: 'Au quotidien' },
  { id: 'money', label: 'Argent et capital' },
  { id: 'company', label: "L'entreprise" },
]

export const GROUPS: readonly {
  id: Exclude<MenuGroupId, 'personal'>
  label: string
  part: Part
}[] = [
  { id: 'messages', label: 'Messagerie', part: 'daily' },
  { id: 'expenses', label: 'Dépenses', part: 'daily' },
  { id: 'signatures', label: 'Signatures', part: 'daily' },
  { id: 'capital', label: 'Capital', part: 'money' },
  { id: 'finances', label: 'Finances', part: 'money' },
  { id: 'documents', label: 'Documents', part: 'company' },
  { id: 'company', label: "Vie de l'entreprise", part: 'company' },
  { id: 'directory', label: 'Annuaire et pôles', part: 'company' },
  { id: 'settings', label: 'Réglages', part: 'company' },
]

export const MENU: readonly MenuEntry[] = [
  {
    path: '/messagerie',
    label: 'Messagerie',
    group: 'messages',
    permission: 'messaging.use',
    testId: 'menu-messaging',
  },
  {
    path: '/capital',
    label: 'Tableau de bord',
    group: 'capital',
    permission: 'capital.read_own',
    testId: 'menu-capital',
  },
  {
    path: '/capital/registre',
    label: 'Registre des mouvements',
    group: 'capital',
    permission: 'capital.read_own',
    testId: 'menu-capital-register',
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
    path: '/masse-salariale',
    label: 'Masse salariale',
    group: 'finances',
    permission: 'payroll.mass_read',
    testId: 'menu-payroll-mass',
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
    aside: true,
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
    path: '/partenaires',
    label: 'Partenaires',
    group: 'company',
    permission: 'partners.use',
    testId: 'menu-partners',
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
    path: '/reinitialisations',
    label: 'Débloquer un compte',
    group: 'directory',
    permission: 'factor_resets.use',
    testId: 'menu-factor-resets',
  },
  {
    path: '/reglages',
    label: 'Réglages',
    group: 'settings',
    permission: 'settings.read',
    or: 'settings.technical',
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

type Reader = {
  permissions: readonly string[]
  capacities: readonly string[]
  employed: boolean
}

/** Au-delà des droits, ce qui n'a pas de sens pour la personne : sa fiche d'associé si elle n'a pas
 * d'actions, ses fiches de paie et le matériel confié si elle n'est pas salariée. */
function pointless(path: string, { capacities, employed }: Reader): boolean {
  if (path === '/fiche') return capacities.length === 0
  if (path === '/fiches-de-paie') return !employed
  if (path === '/patrimoine') return !employed && !capacities.includes('founder')
  return false
}

export function visibleEntries(reader: Reader): MenuEntry[] {
  return MENU.filter(
    (entry) =>
      [entry.permission, entry.or].some((p) => p && reader.permissions.includes(p)) &&
      !pointless(entry.path, reader),
  )
}
