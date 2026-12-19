// Registre des décisions (#17), API simulée : le Président lève un mouvement suspendu. L'effet
// réel (statut, délai, effet) est vérifié par test_decisions.py.
import { expect, test, type Route } from '@playwright/test'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

test('the President records a decision lifting a suspended movement', async ({ page }) => {
  let recorded: Record<string, unknown> | null = null
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-17T17:00:00Z' }),
  )
  await page.route('**/api/decisions', (route) => {
    if (route.request().method() === 'POST') {
      recorded = route.request().postDataJSON() as Record<string, unknown>
      return json(route, 201, {})
    }
    return json(route, 200, { decisions: [] })
  })
  await page.route('**/api/capital', (route) =>
    json(route, 200, {
      total_shares: 0,
      positions: [],
      detail: true,
      my_shareholder_id: null,
      objection_days: 7,
      movements: [
        {
          id: 'm-1',
          status: 'suspended',
          occurred_on: '2026-11-01',
          shares: 100,
          rationale: 'Souscription',
        },
      ],
    }),
  )
  await page.goto('/decisions')
  await page.getByTestId('decision-new').click()
  const form = page.getByTestId('decision-record')
  await form.locator('input[name=title]').fill('Assemblée du 16 novembre')
  await form
    .locator('textarea[name=summary]')
    .fill("L'opposition est examinée, le mouvement reprend")
  await form.getByRole('combobox').first().selectOption('m-1')
  await form.getByRole('button', { name: 'Inscrire' }).click()
  await expect.poll(() => recorded).not.toBeNull()
  expect(recorded).toMatchObject({ capital_movement_id: 'm-1', capital_outcome: 'lift' })
})
