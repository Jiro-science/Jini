// Débloquer un compte (ADR-0052, porteur 22/12/2026), API simulée : le Président ou un fondateur
// débloque une personne en une fois. Les règles (qui débloque, jamais soi-même, ordre de
// l'exécution) sont vérifiées par test_policies_factor_resets.py et test_factor_resets.py.
import { expect, test, type Page, type Route } from '@playwright/test'

import { choose } from './forms.ts'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const DONE = {
  id: 'r-1',
  person_name: 'Emma Fictive',
  reason: 'Téléphone volé',
  method: 'video',
  done_by_name: 'Arnaud Fictif',
  done_at: '2026-12-22T09:00:00Z',
  recovery_sent: true,
}

async function mock(page: Page, people: { id: string; name: string }[], failure?: number) {
  const posted: unknown[] = []
  let resets: unknown[] = []
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-12-22T17:00:00Z' }),
  )
  await page.route('**/api/factor-resets', (route) => {
    if (route.request().method() === 'POST') {
      posted.push(route.request().postDataJSON())
      if (failure) return json(route, failure, { detail: { code: 'accounts_unavailable' } })
      resets = [DONE]
      return json(route, 201, DONE)
    }
    return json(route, 200, { resets, people })
  })
  return posted
}

test('the president unlocks a person in one go', async ({ page }) => {
  const posted = await mock(page, [{ id: 'u-2', name: 'Emma Fictive' }])
  await page.goto('/reinitialisations')
  await page.getByTestId('factor-reset-new').click()
  await page.getByTestId('factor-reset-person').selectOption('u-2')
  await page.getByTestId('factor-reset-reason').fill('Téléphone volé')
  await choose(page, 'method', 'video')
  await page.getByTestId('factor-reset-open').click()
  await expect(page.getByTestId('factor-reset-form')).toHaveCount(0)
  expect(posted).toEqual([{ person_id: 'u-2', reason: 'Téléphone volé', method: 'video' }])
  await expect(page.getByTestId('factor-reset')).toContainText('Emma Fictive')
  await expect(page.getByTestId('factor-reset-status')).toContainText('Mail envoyé')
})

test('a Zitadel failure is never shown as done', async ({ page }) => {
  await mock(page, [{ id: 'u-2', name: 'Emma Fictive' }], 502)
  await page.goto('/reinitialisations')
  await page.getByTestId('factor-reset-new').click()
  await page.getByTestId('factor-reset-person').selectOption('u-2')
  await page.getByTestId('factor-reset-reason').fill('Téléphone volé')
  await page.getByTestId('factor-reset-open').click()
  await expect(page.getByTestId('factor-reset-form')).toBeVisible()
  await expect(page.getByTestId('factor-reset')).toHaveCount(0)
})

test('someone who does not unlock sees no button', async ({ page }) => {
  await mock(page, [])
  await page.goto('/reinitialisations')
  await expect(page.getByText('Aucun compte débloqué')).toBeVisible()
  await expect(page.getByTestId('factor-reset-new')).toHaveCount(0)
})
