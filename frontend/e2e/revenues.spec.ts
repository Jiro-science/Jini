// Recettes (§6.C), API simulée : la finance saisit le chiffre d'affaires du mois ; les totaux
// par mois s'affichent. Les droits réels sont vérifiés par test_revenues.py.
import { expect, test, type Page, type Route } from '@playwright/test'

import { chooseMonth } from './forms.ts'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const VIEW = {
  revenues: [
    {
      id: 'r-1',
      period: '2026-10-01',
      category: 'sales',
      amount_original: '4500000.00',
      currency: 'XAF',
      amount_xaf: '4500000',
      description: "Chiffre d'affaires d'octobre",
      has_file: true,
      corrects_id: null,
    },
  ],
  months: [{ period: '2026-10-01', sales_xaf: '4500000', funding_round_xaf: '0', other_xaf: '0' }],
}

async function mock(page: Page, permissions: string[]) {
  const posted: unknown[] = []
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-17T17:00:00Z' }),
  )
  await page.route('**/api/me', (route) =>
    json(route, 200, {
      connected_at: '2026-11-17T08:00:00Z',
      session_expires_at: '2026-11-17T17:00:00Z',
      previous_login_at: null,
      functions: [],
      capacities: [],
      permissions,
      passkey_required: false,
      passkey_count: 2,
      second_passkey_required: false,
      bootstrap_review_pending: false,
    }),
  )
  await page.route('**/api/revenues', (route) => {
    if (route.request().method() === 'POST') {
      posted.push(route.request().postDataJSON())
      return json(route, 201, {})
    }
    return json(route, 200, VIEW)
  })
  return posted
}

test('finance records the monthly revenue', async ({ page }) => {
  const posted = await mock(page, ['revenues.read', 'revenues.record'])
  await page.goto('/revenues')
  await expect(page.getByTestId('revenue-all')).toContainText('4 500 000')
  // Une courbe par mois : en passant sur un mois, son détail apparaît.
  await expect(page.getByTestId('revenue-columns')).toBeVisible()
  await page.getByTestId('month-point').first().hover()
  await expect(page.getByTestId('month-tip')).toContainText('Total')
  await page.getByTestId('revenue-new').click()
  const form = page.getByTestId('revenue-record')
  await chooseMonth(page, 'revenue-month-choice', '2026-10')
  await form.locator('input[name=amount]').fill('5 200 000')
  await form.locator('input[name=description]').fill("Chiffre d'affaires de novembre")
  await form.getByRole('button', { name: 'Enregistrer' }).click()
  await expect.poll(() => posted.length).toBe(1)
  expect(posted[0]).toMatchObject({ period: '2026-10', category: 'sales', amount: '5200000' })
})

test('a founder reads without the form', async ({ page }) => {
  await mock(page, ['revenues.read'])
  await page.goto('/revenues')
  await expect(page.getByTestId('revenue')).toHaveCount(1)
  await expect(page.getByTestId('revenue-record')).toHaveCount(0)
})
