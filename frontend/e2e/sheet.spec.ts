// Fiche par actionnaire (§6.B), API simulée : chiffres, souscriptions, programmes et prêts ; une
// fiche introuvable affiche un message. Les règles (effectif, périmètre) : test_sheet.py.
import { expect, test, type Route } from '@playwright/test'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const SHEET = {
  shareholder_id: 's-1',
  name: 'Awa Exemple',
  kind: 'external_shareholder',
  mine: true,
  shares: 300,
  total_shares: 400,
  percent: '75.00',
  subscribed_xaf: '3000000',
  paid_xaf: '1000000',
  remaining_xaf: '2000000',
  next_due: '2027-06-30',
  subscriptions: [
    {
      id: 'm-1',
      occurred_on: '2026-11-01',
      shares: 300,
      unit_price: '10000.00',
      subscribed_xaf: '3000000',
      paid_xaf: '1000000',
      remaining_xaf: '2000000',
      due_date: '2027-06-30',
      status: 'effective',
      funding_round: 'Levée phase 1',
    },
  ],
  movements: [
    {
      id: 'm-1',
      type: 'subscription',
      occurred_on: '2026-11-01',
      shares: 300,
      amount_xaf: '3000000',
      status: 'effective',
      outgoing: false,
    },
  ],
  programs: [{ program: 'Application TaxiPay', paid_xaf: '1000000' }],
  loans: [{ id: 'l-1', granted_on: '2025-06-01', amount_xaf: '500000', outstanding_xaf: '200000' }],
}

test('a shareholder reads their own sheet', async ({ page }) => {
  await page.route('**/api/capital/sheet**', (route) => json(route, 200, SHEET))
  await page.goto('/fiche')
  await expect(page.getByTestId('sheet-shares')).toContainText('75,00 %')
  await expect(page.getByTestId('sheet-remaining')).toContainText('30 juin 2027')
  await expect(page.getByTestId('sheet')).toContainText('Application TaxiPay')
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow).toBeLessThanOrEqual(0)
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/sheet-${test.info().project.name}.png`,
      fullPage: true,
    })
})

test("someone else's sheet stays not found", async ({ page }) => {
  await page.route('**/api/capital/sheet**', (route) =>
    json(route, 404, { detail: { code: 'shareholder_not_found', message: 'Introuvable.' } }),
  )
  await page.goto('/fiche?id=s-2')
  await expect(page.getByTestId('sheet-missing')).toBeVisible()
})
