import { lazy, type ComponentType } from 'react'

import { sparing } from './preload'

// Chaque page arrive à part, quand on l'ouvre ou qu'on s'apprête à l'ouvrir (`preload.ts`).
const CODE = new Map<string, () => Promise<unknown>>()
function page<P>(load: () => Promise<{ default: ComponentType<P> }>, ...paths: string[]) {
  for (const path of paths) CODE.set(path, load)
  return lazy(load)
}
export const Panel = page(() => import('./messaging/Panel'))
export const Account = page(() => import('./pages/Account'), '/account')
export const Assets = page(() => import('./pages/Assets'), '/patrimoine')
export const BootstrapReview = page(() => import('./pages/BootstrapReview'))
export const Budgets = page(() => import('./pages/Budgets'), '/budgets')
export const Capital = page(() => import('./pages/Capital'), '/capital', '/capital/registre')
export const Commitments = page(() => import('./pages/Commitments'), '/engagements')
export const Decisions = page(() => import('./pages/Decisions'), '/decisions')
export const Departments = page(() => import('./pages/Departments'), '/departments')
export const Dividends = page(() => import('./pages/Dividends'), '/dividendes')
export const Directory = page(() => import('./pages/Directory'), '/directory')
export const Expenses = page(() => import('./pages/Expenses'), '/expenses')
export const Files = page(() => import('./pages/Files'), '/files')
export const Home = page(() => import('./pages/Home'), '/')
export const Guide = page(() => import('./pages/Guide'), '/guide')
export const Loans = page(() => import('./pages/Loans'), '/prets')
export const Messaging = page(() => import('./pages/Messaging'), '/messagerie')
export const MonthlyReportPage = page(() => import('./pages/MonthlyReport'), '/rapport-mensuel')
export const PayrollMassPage = page(() => import('./pages/PayrollMass'), '/masse-salariale')
export const Objectives = page(() => import('./pages/Objectives'), '/objectifs')
export const MyPayslips = page(() => import('./pages/MyPayslips'), '/fiches-de-paie')
export const Payroll = page(() => import('./pages/Payroll'), '/paie')
export const Programs = page(() => import('./pages/Programs'), '/programmes')
export const Revenues = page(() => import('./pages/Revenues'), '/revenues')
export const SettingsPage = page(() => import('./pages/Settings'), '/reglages')
export const Sheet = page(() => import('./pages/Sheet'), '/fiche')
export const SignIn = page(() => import('./pages/SignIn'))
export const Signup = page(() => import('./pages/Signup'))
export const NotFound = page(() => import('./pages/NotFound'))
export const Statutes = page(() => import('./pages/Statutes'), '/statuts')
export const Templates = page(() => import('./pages/Templates'), '/modeles')
export const Vault = page(() => import('./pages/Vault'), '/coffre-fort')
export const FactorResets = page(() => import('./pages/FactorResets'), '/reinitialisations')
export const Partners = page(() => import('./pages/Partners'), '/partenaires')
export const Signatures = page(() => import('./pages/Signatures'), '/signatures')
export const ExternalSign = page(() => import('./pages/ExternalSign'))
export const Verify = page(() => import('./pages/Verify'), '/verifier')

export function readyCode(path: string): void {
  void CODE.get(path)?.().catch(() => undefined)
}

/** Les pages sous le pouce au téléphone, une à une, quand le navigateur n'a rien à faire. */
const USUAL = ['/', '/messagerie', '/expenses']
export function prepareUsual(paths = USUAL): void {
  const [next, ...others] = paths
  if (!next || sparing()) return
  const load = () =>
    void CODE.get(next)?.().then(
      () => prepareUsual(others),
      () => undefined,
    )
  if ('requestIdleCallback' in window) window.requestIdleCallback(load)
  else setTimeout(load, 200)
}
