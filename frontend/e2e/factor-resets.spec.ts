// Réinitialisation des facteurs (ADR-0052, #70), API simulée : l'administrateur technique ouvre
// une demande, le Président confirme l'identité, l'administrateur exécute. Les règles (qui
// confirme, deux fondateurs pour un rôle sensible, jamais pour soi-même, ordre de l'exécution)
// sont vérifiées par test_policies_factor_resets.py et test_factor_resets.py.
import { expect, test, type Page, type Route } from '@playwright/test'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const RESET = {
  id: 'r-1',
  person_id: 'u-2',
  person_name: 'Emma Fictive',
  reason: 'Téléphone volé',
  opened_by_name: 'Kévin Fictif',
  opened_at: '2026-12-22T09:00:00Z',
  expires_at: '2026-12-23T09:00:00Z',
  status: 'waiting',
  confirmed_by_role: 'president',
  needed: 1,
  confirmations: [],
  blocked_reason: null,
  can_confirm: false,
  can_execute: false,
  executed_at: null,
  recovery_sent: null,
}

async function mock(page: Page, role: 'admin' | 'president', reset: Record<string, unknown>) {
  const posted: { path: string; body: unknown }[] = []
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-12-22T17:00:00Z' }),
  )
  await page.route('**/api/factor-resets**', (route) => {
    const url = new URL(route.request().url())
    if (route.request().method() === 'POST') {
      posted.push({ path: url.pathname, body: route.request().postDataJSON() })
      return json(route, 200, RESET)
    }
    if (url.pathname.endsWith('/people'))
      return json(route, 200, { people: [{ id: 'u-2', name: 'Emma Fictive' }] })
    return json(route, 200, { resets: [reset], can_open: role === 'admin' })
  })
  return posted
}

test('the technical admin opens a reset, then executes it once confirmed', async ({ page }) => {
  const posted = await mock(page, 'admin', {
    ...RESET,
    status: 'ready',
    can_execute: true,
    confirmations: [
      { name: 'Arnaud Fictif', method: 'in_person', confirmed_at: '2026-12-22T09:30:00Z' },
    ],
  })
  await page.goto('/reinitialisations')
  await page.getByTestId('factor-reset-new').click()
  await page.getByTestId('factor-reset-person').selectOption('u-2')
  await page.getByTestId('factor-reset-reason').fill('Téléphone volé')
  await page.getByTestId('factor-reset-open').click()
  await expect(page.getByTestId('factor-reset-form')).toHaveCount(0)

  await page.getByTestId('factor-reset').getByRole('button').click()
  await expect(page.getByTestId('factor-reset-confirmations')).toContainText('en face à face')
  await expect(page.getByTestId('factor-reset-confirm-form')).toHaveCount(0)
  await page.getByTestId('factor-reset-execute').click()
  await expect.poll(() => posted.length).toBe(2)
  expect(posted).toEqual([
    { path: '/api/factor-resets', body: { person_id: 'u-2', reason: 'Téléphone volé' } },
    { path: '/api/factor-resets/r-1/execute', body: {} },
  ])
})

test('the president confirms the identity and cannot open or execute', async ({ page }) => {
  const posted = await mock(page, 'president', { ...RESET, can_confirm: true })
  await page.goto('/reinitialisations')
  await expect(page.getByTestId('factor-reset-new')).toHaveCount(0)
  await page.getByTestId('factor-reset').getByRole('button').click()
  await expect(page.getByTestId('factor-reset-execute')).toHaveCount(0)
  await page.getByTestId('factor-reset-method').selectOption('video')
  await page.getByTestId('factor-reset-confirm').click()
  await expect.poll(() => posted.length).toBe(1)
  expect(posted[0]).toEqual({ path: '/api/factor-resets/r-1/confirm', body: { method: 'video' } })
})

test('a reset nobody can confirm says it is blocked', async ({ page }) => {
  await mock(page, 'admin', { ...RESET, blocked_reason: 'aucun Président pour confirmer' })
  await page.goto('/reinitialisations')
  await page.getByTestId('factor-reset').getByRole('button').click()
  await expect(page.getByTestId('factor-reset-blocked')).toBeVisible()
})
