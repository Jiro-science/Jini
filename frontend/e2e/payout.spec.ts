// Moyen de remboursement (ADR-0034), API simulée : l'employé saisit son mobile money ou son RIB
// et n'en revoit que la fin ; la finance l'affiche à la demande sur une note de frais à payer.
// Les règles (qui voit quoi, authentification récente, mails, audit) sont vérifiées par
// test_expenses.py.
import { expect, test, type Route } from '@playwright/test'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const ME = {
  connected_at: '2026-11-17T09:00:00Z',
  session_expires_at: '2026-11-17T17:00:00Z',
  previous_login_at: null,
  functions: ['employee'],
  capacities: [],
  permissions: ['own_account.read', 'expenses.read', 'expenses.submit', 'payout.own'],
  passkey_required: false,
  passkey_count: 1,
  second_passkey_required: false,
  bootstrap_review_pending: false,
}

test('an employee records a mobile money number and sees only its end', async ({ page }) => {
  let posted: unknown = null
  await page.route('**/api/me', (route) => json(route, 200, ME))
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-17T17:00:00Z' }),
  )
  await page.route('**/api/me/payout-method', (route) => {
    if (route.request().method() === 'POST') {
      posted = route.request().postDataJSON()
      return json(route, 201, {
        payout: {
          kind: 'mobile_money',
          holder: 'Eli Fictif',
          operator: 'airtel',
          ending: '3456',
          recorded_at: '2026-11-17T10:00:00Z',
        },
      })
    }
    return json(route, 200, { payout: null })
  })
  await page.goto('/account')
  await expect(page.getByTestId('payout-none')).toBeVisible()
  await page.getByTestId('payout-edit').click()
  await page.locator('input[name=holder]').fill('Eli Fictif')
  await page.locator('input[name=phone]').fill('074 12 34 56')
  await page.getByTestId('payout-save').click()
  await expect(page.getByTestId('payout-current')).toContainText('3456')
  expect(posted).toEqual({
    kind: 'mobile_money',
    holder: 'Eli Fictif',
    operator: 'airtel',
    phone: '074 12 34 56',
  })
  if (process.env.JINI_SCREENSHOTS)
    await page.getByTestId('payout-method').screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/payout-${test.info().project.name}.png`,
    })
})

test('without the permission, no payout section', async ({ page }) => {
  await page.route('**/api/me', (route) =>
    json(route, 200, { ...ME, permissions: ['own_account.read'] }),
  )
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-17T17:00:00Z' }),
  )
  await page.goto('/account')
  await expect(page.getByTestId('signed-in')).toBeVisible()
  await expect(page.getByTestId('payout-method')).toHaveCount(0)
})
