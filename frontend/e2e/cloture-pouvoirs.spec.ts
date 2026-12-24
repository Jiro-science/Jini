// Rapport mensuel, décision qui nomme, invitation d'un actionnaire et départ (API simulée). Les
// règles (clôture, circuit des décisions, droits, Zitadel) sont vérifiées par les tests backend.
import { expect, test, type Page, type Route } from '@playwright/test'

import { chooseMonth } from './forms.ts'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

async function base(page: Page, permissions: string[]) {
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-17T17:00:00Z' }),
  )
  await page.route('**/api/me', (route) =>
    json(route, 200, {
      connected_at: '2026-11-18T08:00:00Z',
      session_expires_at: '2026-11-18T20:00:00Z',
      previous_login_at: null,
      functions: [],
      capacities: [],
      permissions,
      passkey_count: 2,
      passkey_required: false,
      second_passkey_required: false,
      bootstrap_review_pending: false,
    }),
  )
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow).toBeLessThanOrEqual(0)
}

function series() {
  return Array.from({ length: 12 }, (_, i) => ({
    month: `2026-${String(i + 1).padStart(2, '0')}-01`,
    expenses_xaf: String(1_000_000 + i * 50_000),
    revenues_xaf: String(1_500_000 + i * 20_000),
  }))
}

test('the monthly report shows totals, a chart and its status', async ({ page }) => {
  await base(page, ['monthly_report.read'])
  const asked: string[] = []
  await page.route('**/api/monthly-report**', (route) => {
    asked.push(route.request().url())
    return json(route, 200, {
      month: '2026-10-01',
      status: 'final',
      closes_on: '2026-12-01',
      first_open: '2026-10-01',
      expenses_xaf: '1450000',
      revenues_xaf: '1700000',
      expenses_by_category: [{ label: 'Loyer', amount_xaf: '300000' }],
      revenues_by_category: [{ label: 'sales', amount_xaf: '1700000' }],
      expenses_by_department: [{ label: 'Opérations', amount_xaf: '1450000' }],
      decisions: ['Assemblée annuelle'],
      days: [{ day: '2026-10-05', expenses_xaf: '1450000' }],
      series: series(),
      detail: true,
    })
  })
  await page.goto('/rapport-mensuel')
  await expect(page.getByTestId('report-status')).toHaveText('Définitif')
  await expect(page.getByTestId('report-days')).toBeVisible()
  await expect(page.getByTestId('report-decisions')).toContainText('Assemblée annuelle')
  await chooseMonth(page, 'report-period-month', '2026-09')
  await expect.poll(() => asked.at(-1)).toContain('month=2026-09')
  // « Tous les mois » : les mois clôturés seulement, avec leur courbe.
  await page.getByLabel('Tous les mois').check()
  await expect.poll(() => asked.at(-1)).toContain('/monthly-report/closed')
  await expect(page.getByTestId('report-highlights')).toContainText('Meilleur mois')
  await expect(page.getByTestId('report-chart')).toBeVisible()
  // Passer sur un mois montre ses montants et son solde.
  await page.getByTestId('flow-month').last().hover()
  await expect(page.getByTestId('flow-tip')).toContainText('Solde')
  await noOverflow(page)
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/monthly-${test.info().project.name}.png`,
      fullPage: true,
    })
})

test('a decision appoints a person to the finance function', async ({ page }) => {
  await base(page, ['decisions.read', 'decisions.record'])
  const calls: unknown[] = []
  await page.route('**/api/decisions**', (route) => {
    if (route.request().method() === 'POST') {
      calls.push(route.request().postDataJSON())
      return json(route, 201, {})
    }
    return json(route, 200, { decisions: [] })
  })
  await page.route('**/api/directory', (route) =>
    json(route, 200, {
      people: [{ user_id: 'u-2', given_name: 'Lou', family_name: 'Fictive', functions: [] }],
    }),
  )
  await page.route('**/api/departments', (route) => json(route, 200, { departments: [] }))
  await page.goto('/decisions')
  await page.getByTestId('decision-new').click()
  const form = page.getByTestId('decision-record')
  await form.locator('input[name=title]').fill('Nomination à la finance')
  await form.locator('textarea[name=summary]').fill('Assemblée du 10 novembre : nomination')
  await page.getByTestId('decision-add-appointment').click()
  await form.locator('select[name=person]').selectOption('u-2')
  await form.locator('select[name=role]').selectOption('finance')
  await form.getByRole('button', { name: 'Inscrire' }).click()
  await expect.poll(() => calls.length).toBe(1)
  expect(calls[0]).toMatchObject({
    title: 'Nomination à la finance',
    appointments: [{ kind: 'appoint', person_id: 'u-2', function: 'finance', department_id: null }],
  })
  await noOverflow(page)
})

test('a decision gives a right to a role, pending a founder', async ({ page }) => {
  await base(page, ['decisions.read', 'decisions.record'])
  const calls: unknown[] = []
  await page.route('**/api/decisions**', (route) => {
    if (route.request().method() === 'POST') {
      calls.push(route.request().postDataJSON())
      return json(route, 201, {})
    }
    return json(route, 200, {
      decisions: [],
      right_roles: ['general_manager', 'founder'],
      right_permissions: ['capital.read', 'loans.read'],
    })
  })
  await page.route('**/api/directory', (route) => json(route, 200, { people: [] }))
  await page.route('**/api/departments', (route) => json(route, 200, { departments: [] }))
  await page.goto('/decisions')
  await page.getByTestId('decision-new').click()
  const form = page.getByTestId('decision-record')
  await form.locator('input[name=title]').fill('Droits du directeur général')
  await form
    .locator('textarea[name=summary]')
    .fill('Assemblée : le directeur général voit le capital')
  await page.getByTestId('decision-add-right').click()
  await page.getByTestId('decision-right-permission').selectOption('capital.read')
  await page.getByTestId('decision-right-role').selectOption('general_manager')
  await form.getByRole('button', { name: 'Inscrire' }).click()
  await expect.poll(() => calls.length).toBe(1)
  expect(calls[0]).toMatchObject({
    rights: [{ role: 'general_manager', permission: 'capital.read', granted: true }],
  })
  await noOverflow(page)
})

test('the President lists what to reassign, then closes an account', async ({ page }) => {
  await base(page, ['directory.read', 'people.offboard'])
  let closed = false
  await page.route('**/api/directory', (route) =>
    json(route, 200, {
      people: closed
        ? []
        : [{ user_id: 'u-3', given_name: 'Sam', family_name: 'Fictif', functions: [] }],
    }),
  )
  await page.route('**/api/departments', (route) => json(route, 200, { departments: [] }))
  const calls: unknown[] = []
  await page.route('**/api/people/u-3/departure', (route) => {
    if (route.request().method() === 'POST') {
      calls.push(route.request().postDataJSON())
      closed = true
    }
    return json(route, 200, {
      user_id: 'u-3',
      name: 'Sam Fictif',
      active: !closed,
      direction_functions: [],
      other_functions: [{ label: 'employee' }],
      capacities: [],
      commitments: [{ label: 'Loyer du bureau' }],
      can_close: !closed,
    })
  })
  await page.goto('/directory')
  await page.getByTestId('departure-new').click()
  await page.getByTestId('departure').locator('select[name=person]').selectOption('u-3')
  await page.getByTestId('departure-prepare').click()
  await expect(page.getByTestId('departure-checklist')).toContainText('Loyer du bureau')
  await page.getByTestId('departure').locator('input[name=rationale]').fill('Fin de contrat')
  await page.getByTestId('departure-close').click()
  await expect.poll(() => calls.length).toBe(1)
  expect(calls[0]).toEqual({ rationale: 'Fin de contrat' })
  await expect(page.getByTestId('departure-checklist')).toContainText('Compte clos')
  // La page derrière suit, sans la recharger.
  await expect(page.getByTestId('directory-person')).toHaveCount(0)
})
