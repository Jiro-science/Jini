// Bugs trouvés en simulant l'usage de la démo (23/12/2026), API simulée : double clic, action
// sensible sans connexion récente, erreur hors de vue, page fermée, adresse inconnue.
import { expect, test, type Page, type Route } from '@playwright/test'

import { ACCOUNT } from './messaging.ts'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

/** Page des engagements ; `answer` répond à chaque création, un peu tard. */
async function commitments(page: Page, answer: (route: Route) => Promise<void>) {
  let created = 0
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2030-01-01T00:00:00Z' }),
  )
  await page.route('**/api/commitments**', async (route) => {
    if (route.request().method() === 'POST') {
      created += 1
      await new Promise((resolve) => setTimeout(resolve, 400))
      return answer(route)
    }
    return json(route, 200, {
      commitments: [],
      can_manage: true,
      departments: [{ id: 'd-1', name: 'Opérations' }],
      categories: [{ id: 'k-1', name: 'Loyer' }],
      people: [{ id: 'u-1', name: 'Eli Fictif' }],
    })
  })
  await page.goto('/engagements')
  await page.getByTestId('commitment-new').click()
  const form = page.getByTestId('commitment-create')
  await form.locator('input[name=name]').fill('Loyer')
  await form.locator('input[name=amount]').fill('45 000')
  await form.locator('input[name=first_due_on]').fill('2026-12-01')
  await form.locator('input[name=rationale]').fill('Bureau')
  return { form, created: () => created }
}

test('a double click creates only one record', async ({ page }) => {
  const { form, created } = await commitments(page, (route) => json(route, 200, {}))
  await page.getByTestId('commitment-create-submit').dblclick()
  await expect(form).toHaveCount(0)
  expect(created()).toBe(1)
})

test('the same request can be sent again after a refusal', async ({ page }) => {
  const { form, created } = await commitments(page, (route) => json(route, 500, {}))
  const submit = page.getByTestId('commitment-create-submit')
  await submit.click()
  await expect(form.locator('xpath=..').getByRole('alert')).toBeVisible()
  await submit.click()
  await expect.poll(created).toBe(2)
})

test('a refusal is brought into view, and gone when the window reopens', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 420 })
  const { form } = await commitments(page, (route) => json(route, 422, {}))
  await page.getByTestId('commitment-create-submit').click()
  const alert = form.locator('xpath=..').getByRole('alert')
  await expect(alert).toBeInViewport()
  await page.getByTestId('dialog-close').click()
  await page.getByTestId('commitment-new').click()
  await expect(form).toBeVisible()
  await expect(alert).toHaveCount(0)
})

test('an amount that is not a number is refused before sending', async ({ page }) => {
  const { form, created } = await commitments(page, (route) => json(route, 200, {}))
  await form.locator('input[name=amount]').fill('abc')
  await page.getByTestId('commitment-create-submit').click()
  await expect(form.locator('input[name=amount]:invalid')).toHaveCount(1)
  expect(created()).toBe(0)
})

const refusedOnce = { detail: { code: 'reauthentication_required', message: '…' } }

/** Zitadel, simulé : la petite fenêtre revient aussitôt à l'accueil, connectée. */
async function signInAgain(page: Page, me: { user_id: string; connected_at: string }) {
  await page.context().route('**/api/auth/login', (route) => {
    Object.assign(me, { connected_at: '2026-12-18T12:00:00Z' })
    return route.fulfill({ status: 302, headers: { location: '/' } })
  })
}

async function identified(page: Page) {
  const me = { ...ACCOUNT }
  await page.route('**/api/me', (route) => json(route, 200, me))
  return me
}

test('a sensitive action resumes by itself, once, after a confirmation', async ({ page }) => {
  const me = await identified(page)
  await signInAgain(page, me)
  let asked = 0
  const { form, created } = await commitments(page, (route) => {
    asked += 1
    return asked === 1 ? json(route, 403, refusedOnce) : json(route, 201, {})
  })
  await page.getByTestId('commitment-create-submit').click()
  const popup = page.waitForEvent('popup')
  await page.getByTestId('reconnect-open').click()
  await popup
  await expect(form).toHaveCount(0, { timeout: 10_000 })
  await expect(page.getByTestId('reconnect')).toHaveCount(0)
  // La demande refusée, puis la même, une seule fois.
  expect(created()).toBe(2)
})

test('someone else signing in never sends the action', async ({ page }) => {
  const me = await identified(page)
  await page.context().route('**/api/auth/login', (route) => {
    Object.assign(me, { connected_at: '2026-12-18T12:00:00Z', user_id: 'someone-else' })
    return route.fulfill({ status: 302, headers: { location: '/' } })
  })
  const { created } = await commitments(page, (route) => json(route, 403, refusedOnce))
  await page.getByTestId('commitment-create-submit').click()
  const reload = page.waitForEvent('load')
  await page.getByTestId('reconnect-open').click()
  await reload
  await expect(page.getByTestId('reconnect')).toHaveCount(0)
  expect(created()).toBe(1)
})

test('giving up the confirmation keeps the form', async ({ page }) => {
  await identified(page)
  const { form, created } = await commitments(page, (route) => json(route, 403, refusedOnce))
  await page.getByTestId('commitment-create-submit').click()
  const reconnect = page.getByTestId('reconnect')
  await reconnect.getByTestId('dialog-close').click()
  await expect(reconnect).toHaveCount(0)
  await expect(form.locator('input[name=name]')).toHaveValue('Loyer')
  expect(created()).toBe(1)
})

test('the end of the session is announced, and one click continues', async ({ page }) => {
  await identified(page)
  let awake = false
  await page.route('**/api/auth/session', (route) => {
    if (!route.request().headers()['x-jini-passive']) awake = true
    const at = (minutes: number) => new Date(Date.now() + minutes * 60_000).toISOString()
    return json(route, 200, {
      csrf_token: 'x',
      closes_at: at(awake ? 120 : 1),
      expires_at: at(600),
    })
  })
  await page.goto('/account')
  const notice = page.getByTestId('session-end')
  await expect(notice).toHaveAttribute('data-state', 'soon')
  await notice.getByRole('button').click()
  await expect(notice).toHaveCount(0)
  expect(awake).toBe(true)
})

test('a closed session says so', async ({ page }) => {
  await identified(page)
  await page.route('**/api/auth/session', (route) => json(route, 401, {}))
  await page.goto('/account')
  await expect(page.getByTestId('session-end')).toHaveAttribute('data-state', 'closed')
})

test('a closed page says so', async ({ page }) => {
  await page.route('**/api/**', (route) => json(route, 403, { detail: { code: 'forbidden' } }))
  for (const path of ['/capital', '/capital/registre', '/decisions', '/reinitialisations']) {
    await page.goto(path)
    await expect(page.getByRole('alert')).toContainText('ouvert')
  }
})

test('departments are read-only without the permission', async ({ page }) => {
  await page.route('**/api/departments', (route) =>
    json(route, 200, {
      departments: [{ id: 'd-1', code: 'ops', name: 'Opérations', active: true }],
    }),
  )
  await page.goto('/departments')
  await expect(page.getByTestId('department')).toHaveCount(1)
  await expect(page.getByTestId('department-new')).toHaveCount(0)
  await expect(page.getByTestId('department-edit')).toHaveCount(0)
})

test('an unknown address says so', async ({ page }) => {
  await page.goto('/nulle-part')
  await expect(page.getByTestId('not-found')).toBeVisible()
})

test('a finished session always offers to sign in again', async ({ page }) => {
  await page.route('**/api/**', (route) => json(route, 401, {}))
  for (const path of ['/expenses', '/capital', '/directory', '/account']) {
    await page.goto(path)
    await expect(page.getByTestId('sign-in-link')).toHaveAttribute('href', '/api/auth/login')
  }
})

test('a busy server is asked again by itself, and the record is created once', async ({ page }) => {
  let refused = 0
  const { form, created } = await commitments(page, (route) => {
    refused += 1
    if (refused > 2) return json(route, 200, {})
    return route.fulfill({ status: 503, headers: { 'Retry-After': '1' }, json: { detail: 'x' } })
  })
  await page.getByTestId('commitment-create-submit').click()
  await expect(form).toHaveCount(0, { timeout: 10_000 })
  expect(created()).toBe(3)
})

test('another 503 is shown at once, never sent again', async ({ page }) => {
  const { form, created } = await commitments(page, (route) => json(route, 503, {}))
  await page.getByTestId('commitment-create-submit').click()
  await expect(form.locator('xpath=..').getByRole('alert')).toBeVisible()
  expect(created()).toBe(1)
})
