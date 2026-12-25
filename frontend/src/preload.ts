// Avant même le clic : le code et les données d'une page se préparent quand la souris s'arrête sur son
// lien, ou dès que le doigt le touche. Rien n'est écrit sur l'appareil (`memory.ts`), rien ne prolonge
// la session, et le serveur répond selon les mêmes droits qu'à l'ouverture de la page.

import {
  fetchAssets,
  fetchBudgets,
  fetchCapital,
  fetchCapitalReports,
  fetchCommitments,
  fetchContributions,
  fetchDecisions,
  fetchDepartments,
  fetchDirectory,
  fetchDividends,
  fetchExpenses,
  fetchGuide,
  fetchLoans,
  fetchMyPayslips,
  fetchObjectives,
  fetchPartners,
  fetchPayroll,
  fetchPayrollMass,
  fetchPrograms,
  fetchRevenues,
  fetchSignatures,
  fetchStatutes,
  fetchTemplates,
  fetchTodo,
  fetchVault,
} from './api'
import { fetchExpenseRequests } from './expenseRequests'
import { isoToday } from './format'
import { readAhead } from './memory'
import { fetchOverview, knownOverview } from './messaging/api'

const month = () => isoToday().slice(0, 7)
const capital = () => [fetchCapital(), fetchCapitalReports(), fetchContributions()]

/** Les lectures de l'ouverture d'une page. Aucune ne laisse de trace au journal d'audit : une page
 * qu'on n'a pas ouverte n'y paraît jamais consultée. Le compte n'y est pas : la page ouverte le demande
 * elle-même, et c'est cette demande qui prolonge la session. */
const DATA: Readonly<Record<string, () => Promise<unknown>[]>> = {
  '/': () => [fetchTodo()],
  '/budgets': () => [fetchBudgets(`${month()}-01`)],
  '/capital': capital,
  '/capital/registre': capital,
  '/coffre-fort': () => [fetchVault()],
  '/decisions': () => [fetchDecisions()],
  '/departments': () => [fetchDepartments()],
  '/directory': () => [fetchDirectory(), fetchDepartments()],
  '/dividendes': () => [fetchDividends()],
  '/engagements': () => [fetchCommitments()],
  '/expenses': () => [fetchExpenses(), fetchExpenseRequests()],
  '/fiches-de-paie': () => [fetchMyPayslips()],
  '/guide': () => [fetchGuide()],
  '/masse-salariale': () => [fetchPayrollMass(month())],
  '/messagerie': () => (knownOverview() ? [] : [fetchOverview(true)]),
  '/modeles': () => [fetchTemplates()],
  '/objectifs': () => [fetchObjectives()],
  '/paie': () => [fetchPayroll(month())],
  '/partenaires': () => [fetchPartners()],
  '/patrimoine': () => [fetchAssets()],
  '/prets': () => [fetchLoans()],
  '/programmes': () => [fetchPrograms()],
  '/revenues': () => [fetchRevenues()],
  '/signatures': () => [fetchSignatures(), fetchDirectory()],
  '/statuts': () => [fetchStatutes()],
}

export function readPage(path: string): Promise<unknown> {
  const reads = DATA[path]
  return reads ? readAhead(reads) : Promise.resolve()
}

/** Une souris qui traverse le menu ne demande rien : il faut qu'elle s'arrête. */
const PAUSE = 70

/** Connexion comptée ou très lente : rien d'avance. */
export function sparing(): boolean {
  const { connection } = navigator as {
    connection?: { saveData?: boolean; effectiveType?: string }
  }
  return connection?.saveData === true || /2g/.test(connection?.effectiveType ?? '')
}

/** Suit la souris, le doigt et le clavier ; `code` charge la page d'un chemin. */
export function watchLinks(code: (path: string) => void): () => void {
  let waiting: number | undefined
  let over: Element | null = null
  const ready = (link: HTMLAnchorElement) => {
    const url = new URL(link.href)
    if (url.origin !== location.origin || url.pathname === location.pathname || sparing()) return
    code(url.pathname)
    void readPage(url.pathname)
  }
  const linkOf = (event: Event) =>
    (event.target as Element | null)?.closest?.<HTMLAnchorElement>('a[href]') ?? null
  const hover = (event: PointerEvent) => {
    const link = linkOf(event)
    if (link === over) return
    over = link
    window.clearTimeout(waiting)
    if (link && event.pointerType === 'mouse') waiting = window.setTimeout(() => ready(link), PAUSE)
  }
  const press = (event: Event) => {
    const link = linkOf(event)
    if (link) ready(link)
  }
  document.addEventListener('pointerover', hover, { passive: true })
  document.addEventListener('pointerdown', press, { passive: true })
  document.addEventListener('focusin', press)
  return () => {
    window.clearTimeout(waiting)
    document.removeEventListener('pointerover', hover)
    document.removeEventListener('pointerdown', press)
    document.removeEventListener('focusin', press)
  }
}
