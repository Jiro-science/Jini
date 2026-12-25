// Seconde passkey exigée des rôles sensibles, recommandée aux autres (D19, ADR-0014, ADR-0023) :
// parcours d'interface sur « Mon compte », API simulée. La règle (droits en attente, relevé
// dans Zitadel, lien pour soi seulement) est vérifiée par les tests du backend
// (test_second_passkey.py) ; l'enregistrement réel d'une passkey par passkey.spec.ts.
import { expect, test, type Page, type Route } from '@playwright/test'

const BASE = ['bootstrap.review', 'directory.read', 'own_account.read', 'own_session.manage']

function account(overrides: Record<string, unknown>) {
  return {
    connected_at: '2026-11-15T09:00:00Z',
    session_expires_at: '2026-11-15T17:00:00Z',
    previous_login_at: null,
    functions: ['president'],
    capacities: [],
    permissions: BASE,
    passkey_required: false,
    passkey_count: 1,
    second_passkey_required: true,
    bootstrap_review_pending: false,
    ...overrides,
  }
}

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

async function mockAccount(page: Page, me: unknown) {
  await page.route('**/api/me', (route) => json(route, 200, me))
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-15T17:00:00Z' }),
  )
}

test('a sensitive role is asked for a second passkey, then gets its rights', async ({ page }) => {
  await mockAccount(page, account({}))
  await page.route('**/api/me/passkeys/refresh', (route) => {
    expect(route.request().headers()['x-csrf-token']).toBe('csrf')
    const opened = account({
      passkey_count: 2,
      second_passkey_required: false,
      permissions: [...BASE, 'departments.manage'],
    })
    void page.route('**/api/me', (me) => json(me, 200, opened))
    return json(route, 200, opened)
  })

  await page.goto('/account')
  const notice = page.getByTestId('second-passkey-required')
  await expect(notice).toBeVisible()
  // Lien vers l'API (redirection côté serveur), dans un nouvel onglet.
  await page.getByTestId('add-device-button').click()
  await page.getByTestId('device-phone').click()
  const link = page.getByTestId('passkey-setup-link')
  await expect(link).toHaveAttribute('href', '/api/me/passkeys/setup')
  await expect(link).toHaveAttribute('target', '_blank')
  await expect(page.getByTestId('nav-menu-departments')).toHaveCount(0)
  await page.getByTestId('dialog-close').click()

  await page.getByTestId('passkey-refresh').click()

  await expect(notice).toHaveCount(0)
  await expect(page.getByTestId('nav-menu-departments')).toHaveCount(1)
})

test('a failed check keeps the notice and says so', async ({ page }) => {
  await mockAccount(page, account({}))
  await page.route('**/api/me/passkeys/refresh', (route) =>
    json(route, 429, { detail: 'Trop de requêtes. Réessayez plus tard.' }),
  )

  await page.goto('/account')
  await page.getByTestId('passkey-refresh').click()

  await expect(page.getByTestId('passkey-refresh-error')).toBeVisible()
  await expect(page.getByTestId('second-passkey-required')).toBeVisible()
})

test('an account without passkey is advised to add one', async ({ page }) => {
  await mockAccount(
    page,
    account({ functions: ['employee'], passkey_count: 0, second_passkey_required: false }),
  )

  await page.goto('/account')

  await expect(page.getByTestId('passkey-recommended')).toBeVisible()
  await expect(page.getByTestId('second-passkey-required')).toHaveCount(0)
})

test('an account with one passkey is advised to add a backup one', async ({ page }) => {
  // Codes de secours reportés (#75) : la seconde passkey est le secours recommandé (ADR-0014).
  await mockAccount(
    page,
    account({ functions: ['employee'], passkey_count: 1, second_passkey_required: false }),
  )

  await page.goto('/account')

  await expect(page.getByTestId('backup-passkey-recommended')).toBeVisible()
  await expect(page.getByTestId('add-device-button')).toBeVisible()
  await expect(page.getByTestId('second-passkey-required')).toHaveCount(0)
})

test('no more advice once the passkeys are there, but another device can be added', async ({
  page,
}) => {
  await mockAccount(page, account({ passkey_count: 2, second_passkey_required: false }))

  await page.goto('/account')

  await expect(page.getByTestId('signed-in')).toBeVisible()
  await expect(page.getByTestId('passkey-recommended')).toHaveCount(0)
  await expect(page.getByTestId('backup-passkey-recommended')).toHaveCount(0)
  await expect(page.getByTestId('second-passkey-required')).toHaveCount(0)
  await page.getByTestId('add-device-button').click()
  await page.getByTestId('device-this').click()
  await expect(page.getByTestId('passkey-setup-link')).toBeVisible()
})

test('another computer is opened by the phone: nothing to register', async ({ page }) => {
  await mockAccount(page, account({ passkey_count: 2, second_passkey_required: false }))
  await page.goto('/account')
  await page.getByTestId('add-device-button').click()
  await page.getByTestId('device-computer').click()
  await expect(page.getByTestId('device-steps')).toBeVisible()
  await expect(page.getByTestId('passkey-setup-link')).toHaveCount(0)
  await page.getByTestId('device-back').click()
  await expect(page.getByTestId('device-phone')).toBeVisible()
})

test('back on the tab after adding a third device, Jini counts it and says so', async ({
  page,
}) => {
  await mockAccount(page, account({ passkey_count: 2, second_passkey_required: false }))
  let refreshed = 0
  await page.route('**/api/me/passkeys/refresh', (route) => {
    refreshed += 1
    return json(route, 200, account({ passkey_count: 3, second_passkey_required: false }))
  })
  await page.route('**/api/me/passkeys/setup', (route) => route.fulfill({ body: 'Zitadel' }))
  await page.goto('/account')
  const comeBack = () => page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  // Personne n'est parti ajouter un appareil : rien à relever.
  await comeBack()
  await page.getByTestId('add-device-button').click()
  await page.getByTestId('device-phone').click()
  expect(refreshed).toBe(0)
  const opened = page.waitForEvent('popup')
  await page.getByTestId('passkey-setup-link').click()
  await (await opened).close()
  await comeBack()
  await expect(page.getByTestId('device-added')).toBeVisible()
  await expect(page.getByTestId('add-device')).toHaveCount(0)
})

test('the sign-in page helps with a new device', async ({ page }) => {
  await page.route('**/api/me', (route) => json(route, 401, { detail: 'x' }))
  await page.goto('/sign-in')
  await page.getByTestId('new-device').locator('summary').click()
  await expect(page.getByTestId('new-device').locator('dl')).toBeVisible()
})

test('back from Zitadel after adding a passkey, Jini counts it by itself', async ({ page }) => {
  await mockAccount(
    page,
    account({ functions: [], passkey_count: 0, second_passkey_required: false }),
  )
  let refreshed = 0
  await page.route('**/api/me/passkeys/refresh', (route) => {
    refreshed += 1
    return json(
      route,
      200,
      account({ functions: [], passkey_count: 1, second_passkey_required: false }),
    )
  })
  await page.goto('/account?passkey=added')
  await expect.poll(() => refreshed).toBeGreaterThan(0)
  await expect(page).toHaveURL('/account')
  await expect(page.getByTestId('backup-passkey-recommended')).toBeVisible()
})
