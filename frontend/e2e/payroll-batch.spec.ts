// Paie, première version (#170), API simulée : dépôt groupé des fiches du mois (Jini propose,
// la finance corrige et confirme, tout part ensemble) et masse salariale sans aucun salaire.
import { expect, test, type Page, type Route } from '@playwright/test'

import { chooseMonth } from './forms.ts'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

async function signIn(page: Page, permissions: string[]) {
  await page.route('**/api/me', (route) =>
    json(route, 200, {
      given_name: 'Fia',
      connected_at: '2026-12-18T08:00:00Z',
      session_expires_at: '2026-12-18T20:00:00Z',
      previous_login_at: null,
      functions: ['finance'],
      capacities: [],
      permissions,
      passkey_required: false,
      passkey_count: 1,
      second_passkey_required: false,
      bootstrap_review_pending: false,
    }),
  )
  await page.route('**/api/auth/session', (route) => json(route, 200, { csrf_token: 'jeton' }))
  await page.route('**/api/todo', (route) =>
    json(route, 200, { tasks: [], dashboard: { my_shares: null, total_shares: null } }),
  )
  await page.route('**/api/directory', (route) => json(route, 200, { people: [] }))
}

function person(user_id: string, name: string, slips: number) {
  return {
    user_id,
    name,
    department: null,
    contract: null,
    items: [],
    payslips: Array.from({ length: slips }, (_, i) => ({
      id: `${user_id}-${i}`,
      period: '2026-12',
      source: 'uploaded',
      rectification: false,
      rationale: null,
      created_at: '2026-12-18T08:00:00Z',
    })),
  }
}

const VIEW = {
  period: '2026-12',
  departments: [],
  totals: { gross_xaf: '0', net_xaf: '0', payslips: 1 },
  employees: [
    person('eli', 'Eli Fictif', 0),
    person('pia', 'Pia Fictif', 1),
    person('leo', 'Léo Fictif', 0),
  ],
}

const pdf = (name: string) => ({ name, mimeType: 'application/pdf', buffer: Buffer.from('%PDF') })

test('the month payslips go out together, once each person is confirmed', async ({ page }) => {
  let deposited: unknown
  let uploads = 0
  await signIn(page, ['payroll.manage'])
  await page.route('**/api/payroll?*', (route) => json(route, 200, VIEW))
  await page.route('**/api/payroll/payslips/match', (route) =>
    json(route, 200, {
      lines: [
        { filename: 'eli fictif.pdf', user_id: 'eli' },
        { filename: 'pia fictif.pdf', user_id: 'pia' },
        { filename: 'scan001.pdf', user_id: null },
      ],
    }),
  )
  await page.route('**/api/files', (route) => {
    uploads += 1
    return json(route, 201, {
      id: `f${uploads}`,
      name: 'x.pdf',
      kind: 'pdf',
      size_bytes: 4,
      uploaded_at: '2026-12-18T08:00:00Z',
    })
  })
  await page.route('**/api/payroll/payslips/batch', (route) => {
    deposited = route.request().postDataJSON()
    return json(route, 201, { payslips: 2 })
  })
  await page.goto('/paie')
  await chooseMonth(page, 'payroll-month', '2026-12')
  await page
    .getByTestId('payroll-batch-files')
    .setInputFiles([pdf('eli fictif.pdf'), pdf('pia fictif.pdf'), pdf('scan001.pdf')])

  const lines = page.getByTestId('payroll-batch-line')
  await expect(lines).toHaveCount(3)
  await expect(lines.nth(0).getByTestId('payroll-batch-person')).toHaveValue('eli')
  // Un fichier sans personne : rien ne part tant qu'il n'est ni attribué ni retiré.
  await expect(page.getByTestId('payroll-batch-send')).toBeDisabled()
  // Deux fois la même personne : signalé, toujours bloqué.
  await lines.nth(2).getByTestId('payroll-batch-person').selectOption('eli')
  await expect(lines.nth(2)).toContainText('déjà une fiche dans la liste')
  await expect(page.getByTestId('payroll-batch-send')).toBeDisabled()
  await lines.nth(2).getByTestId('payroll-batch-remove').click()
  await expect(lines).toHaveCount(2)
  // Pia a déjà une fiche ce mois-ci : une rectificative demande son pourquoi.
  await lines.nth(1).getByLabel('Pourquoi corriger la fiche déjà envoyée').fill('Prime oubliée')
  await page.getByTestId('payroll-batch-send').click()

  await expect(page.getByTestId('payroll-batch')).toHaveCount(0)
  await expect(page.getByRole('status')).toContainText('2 fiches envoyées')
  expect(uploads).toBe(2)
  expect(deposited).toEqual({
    period: '2026-12',
    lines: [
      { user_id: 'eli', file_id: 'f1' },
      { user_id: 'pia', file_id: 'f2', rationale: 'Prime oubliée' },
    ],
  })
})

test('the payroll mass shows departments, never a person', async ({ page }) => {
  await signIn(page, ['payroll.mass_read'])
  await page.route('**/api/payroll/mass?*', (route) =>
    json(route, 200, {
      period: '2026-12',
      headcount: 5,
      total_xaf: '2500000',
      groups: [
        {
          department_id: 'ops',
          name: 'Opérations',
          headcount: 3,
          total_xaf: '1500000',
          budget_xaf: '2000000',
        },
        {
          department_id: null,
          name: 'Autres pôles',
          headcount: 2,
          total_xaf: '1000000',
          budget_xaf: null,
        },
      ],
    }),
  )
  await page.goto('/masse-salariale')
  await expect(page.getByTestId('mass-total')).toContainText('5 personnes')
  await expect(page.getByTestId('mass-line')).toHaveCount(2)
  await expect(page.getByTestId('mass-line').first()).toContainText('Opérations')
  await expect(page.getByText('« Autres pôles » réunit les personnes rattachées')).toBeVisible()
})

test('without any contract the payroll mass says so', async ({ page }) => {
  await signIn(page, ['payroll.mass_read'])
  await page.route('**/api/payroll/mass?*', (route) =>
    json(route, 200, { period: '2026-12', headcount: 0, total_xaf: null, groups: [] }),
  )
  await page.goto('/masse-salariale')
  await expect(page.getByTestId('mass-hidden')).toBeVisible()
  await expect(page.getByTestId('mass-total')).toHaveCount(0)
})

test('the payroll month goes from January 2025 to twelve months ahead', async ({ page }) => {
  await page.clock.setFixedTime(new Date('2025-02-10T10:00:00'))
  await signIn(page, ['payroll.mass_read'])
  await page.route('**/api/payroll/mass?*', (route) =>
    json(route, 200, { period: '2025-02', headcount: 0, total_xaf: null, groups: [] }),
  )
  await page.goto('/masse-salariale')
  const previous = page.getByTestId('mass-month-previous')
  await previous.click()
  await expect(previous).toBeDisabled()
  await page.getByTestId('mass-month-open').click()
  await expect(page.getByLabel('Année précédente')).toBeDisabled()
  await page.getByLabel('Année suivante').click()
  await expect(page.getByTestId('mass-month-2026-02')).toBeEnabled()
  await expect(page.getByTestId('mass-month-2026-03')).toBeDisabled()
})
