// Prêts à l'entreprise (§6.B), API simulée : la finance enregistre un prêt d'un tiers et un
// remboursement. Les règles (restant dû, refus, périmètre) : test_loans.py.
import { expect, test, type Route } from '@playwright/test'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const LOAN = {
  id: 'l-1',
  lender_kind: 'third_party',
  lender: 'Eve Supposée',
  mine: false,
  amount_xaf: '1000000',
  currency: 'XAF',
  amount_original: '1000000.00',
  granted_on: '2025-06-01',
  maturity_on: null,
  monthly_interest_rate: '5.0000',
  conditions: null,
  rationale: 'Trésorerie du lancement',
  outstanding_xaf: '600000',
  interest_paid_xaf: '50000',
  repayments: [{ kind: 'principal', amount_xaf: '400000', paid_on: '2025-07-01' }],
}

test('finance records a third-party loan and a repayment', async ({ page }) => {
  const posted: { url: string; body: unknown }[] = []
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-17T17:00:00Z' }),
  )
  await page.route('**/api/loans**', (route) => {
    if (route.request().method() === 'POST') {
      posted.push({ url: route.request().url(), body: route.request().postDataJSON() })
      return json(route, 201, LOAN)
    }
    return json(route, 200, { loans: [LOAN], can_manage: true, shareholders: [] })
  })
  await page.goto('/prets')
  await expect(page.getByTestId('loan-outstanding')).toContainText('600')
  await page.getByTestId('loan-new').click()
  const form = page.getByTestId('loan-form')
  await form.locator('input[name=lender_name]').fill('Gus Hypothèse')
  await form.locator('input[name=amount]').fill('500 000')
  await form.locator('input[name=granted_on]').fill('2026-01-10')
  await form.locator('input[name=rationale]').fill('Achat de véhicules')
  await page.getByTestId('loan-submit').click()
  await expect.poll(() => posted.length).toBe(1)
  expect(posted[0]?.body).toMatchObject({
    lender_kind: 'third_party',
    lender_name: 'Gus Hypothèse',
    shareholder_id: null,
    amount: '500000',
    monthly_interest_rate: null,
  })
  await page.getByTestId('loan').getByRole('button').click()
  await page.getByTestId('loan-repay').click()
  await page.locator('input[name=amount]').first().fill('100000')
  await page.locator('input[name=paid_on]').fill('2026-02-10')
  await page.locator('[data-testid=loan-sheet] input[name=rationale]').fill('Échéance de février')
  await page.getByTestId('loan-repay-confirm').click()
  await expect.poll(() => posted.at(-1)?.url).toContain('/api/loans/l-1/repayments')
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow).toBeLessThanOrEqual(0)
})
