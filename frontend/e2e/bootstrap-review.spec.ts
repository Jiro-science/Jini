// Confirmation de l'initialisation (#16, ADR-0022) : parcours d'interface, API simulée.
// Le circuit réel (qui voit, qui répond, passkey, authentification récente, droits ouverts
// après deux confirmations) est vérifié par les tests du backend (test_bootstrap_review.py).
// Ici : l'invitation sur « Mon compte », la page, la confirmation, la contestation et les refus.
import { expect, test, type Page, type Route } from '@playwright/test'

const RUN_ID = '5b6f4f8e-3c55-4a8f-9a07-6a1f3c1b2d10'

const ACCOUNT = {
  connected_at: '2026-11-15T09:00:00Z',
  session_expires_at: '2026-11-15T17:00:00Z',
  previous_login_at: null,
  functions: [],
  capacities: [],
  permissions: ['bootstrap.review', 'directory.read', 'own_account.read', 'own_session.manage'],
  passkey_required: false,
  passkey_count: 2,
  second_passkey_required: false,
  bootstrap_review_pending: true,
}

function review(overrides: Record<string, unknown> = {}) {
  return {
    run_id: RUN_ID,
    file_sha256: 'ab'.repeat(32),
    executed_at: '2026-11-15T08:30:00Z',
    status: 'pending',
    my_review: null,
    can_review: true,
    people: [
      {
        given_name: 'Awa',
        family_name: 'Exemple',
        email: 'awa@example.org',
        functions: [{ function: 'president', department: 'Direction', since: '2024-03-01' }],
        capacities: [{ capacity: 'founder', since: '2023-01-15' }],
      },
    ],
    ...overrides,
  }
}

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

async function mockApi(page: Page, answer: (route: Route) => Promise<void>) {
  await page.route('**/api/me', (route) => json(route, 200, ACCOUNT))
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-15T17:00:00Z' }),
  )
  await page.route('**/api/bootstrap/review', (route) => json(route, 200, review()))
  await page.route('**/api/bootstrap/review/*', answer)
}

test('a reviewer is invited from the account page and confirms', async ({ page }) => {
  let sent: unknown = null
  await mockApi(page, async (route) => {
    expect(route.request().url()).toMatch(/\/confirm$/)
    expect(route.request().headers()['x-csrf-token']).toBe('csrf')
    sent = route.request().postDataJSON()
    await json(route, 200, review({ status: 'pending', my_review: 'confirmed', can_review: false }))
  })

  await page.goto('/account')
  await page.getByTestId('bootstrap-review-link').click()
  await expect(page).toHaveURL(/\/initialisation$/)
  await expect(page.getByTestId('bootstrap-fingerprint')).toHaveText('ab'.repeat(32))
  await expect(page.getByTestId('bootstrap-person')).toHaveCount(1)
  await expect(page.getByTestId('bootstrap-status')).toHaveAttribute('data-status', 'pending')

  await page.getByTestId('bootstrap-confirm').click()

  await expect(page.getByTestId('bootstrap-my-review')).toHaveAttribute('data-outcome', 'confirmed')
  await expect(page.getByTestId('bootstrap-confirm')).toHaveCount(0)
  expect(sent).toEqual({ run_id: RUN_ID })
})

test('a reviewer contests with a reason', async ({ page }) => {
  let sent: unknown = null
  await mockApi(page, async (route) => {
    expect(route.request().url()).toMatch(/\/contest$/)
    sent = route.request().postDataJSON()
    await json(
      route,
      200,
      review({ status: 'contested', my_review: 'contested', can_review: false }),
    )
  })

  await page.goto('/initialisation')
  const contest = page.getByTestId('bootstrap-contest')
  await expect(contest.getByRole('button')).toBeDisabled()
  await contest.locator('textarea[name=reason]').fill('La date de nomination est fausse')
  await contest.getByRole('button').click()

  await expect(page.getByTestId('bootstrap-status')).toHaveAttribute('data-status', 'contested')
  await expect(page.getByTestId('bootstrap-my-review')).toHaveAttribute('data-outcome', 'contested')
  expect(sent).toEqual({ run_id: RUN_ID, reason: 'La date de nomination est fausse' })
})

test('an old authentication asks to sign in again', async ({ page }) => {
  await mockApi(page, (route) =>
    json(route, 403, { detail: { code: 'reauthentication_required', message: '…' } }),
  )

  await page.goto('/initialisation')
  await page.getByTestId('bootstrap-confirm').click()

  // Sans confirmation d'identité, rien ne part et la page le dit.
  await page.getByTestId('reconnect').getByTestId('dialog-close').click()
  await expect(page.getByTestId('bootstrap-reauthentication')).toBeVisible()
  await expect(page.getByTestId('bootstrap-my-review')).toHaveCount(0)
})

test('someone outside the file sees nothing', async ({ page }) => {
  await page.route('**/api/bootstrap/review', (route) =>
    json(route, 404, { detail: { code: 'bootstrap_not_found', message: '…' } }),
  )

  await page.goto('/initialisation')

  await expect(page.getByTestId('bootstrap-none')).toBeVisible()
  await expect(page.getByTestId('bootstrap-people')).toHaveCount(0)
})

test('a session without passkey is asked to sign in with it', async ({ page }) => {
  await page.route('**/api/bootstrap/review', (route) =>
    json(route, 403, { detail: { code: 'passkey_required', message: '…' } }),
  )

  await page.goto('/initialisation')

  await expect(page.getByTestId('bootstrap-passkey')).toBeVisible()
})
