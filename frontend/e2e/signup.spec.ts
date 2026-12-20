// Inscription (#19), API simulée : une personne non listée s'inscrit par son lien ; la finance
// crée un lien depuis l'annuaire. Les règles (durée, usage unique, doublon, compte en attente)
// sont vérifiées par test_signup.py.
import { expect, test, type Route } from '@playwright/test'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const TOKEN = 'S'.repeat(43)

test('a person signs up through a link and waits for a decision', async ({ page }) => {
  const calls: unknown[] = []
  await page.route(`**/api/signup/${TOKEN}`, (route) => {
    if (route.request().method() === 'POST') {
      calls.push(route.request().postDataJSON())
      return json(route, 201, { status: 'pending' })
    }
    return json(route, 200, { purpose: 'shareholder', expires_at: '2026-11-25T10:00:00Z' })
  })
  await page.goto(`/inscription/${TOKEN}`)
  const form = page.getByTestId('signup-form')
  await expect(page.getByRole('main')).toContainText('futur associé')
  await form.locator('input[name=given_name]').fill('Noé')
  await form.locator('input[name=family_name]').fill('Inventé')
  await form.locator('input[name=email]').fill('noe.invente@example.org')
  await form.getByRole('button', { name: "M'inscrire" }).click()
  await expect(page.getByTestId('signup-done')).toBeVisible()
  expect(calls[0]).toEqual({
    given_name: 'Noé',
    family_name: 'Inventé',
    email: 'noe.invente@example.org',
  })
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow).toBeLessThanOrEqual(0)
})

test('an expired link says so', async ({ page }) => {
  await page.route(`**/api/signup/${TOKEN}`, (route) =>
    json(route, 404, { detail: { code: 'signup_link_invalid' } }),
  )
  await page.goto(`/inscription/${TOKEN}`)
  await expect(page.getByTestId('signup-error')).toContainText('expiré')
})

test('finance creates a signup link from the directory', async ({ page }) => {
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-18T17:00:00Z' }),
  )
  await page.route('**/api/me', (route) =>
    json(route, 200, {
      connected_at: '2026-11-18T08:00:00Z',
      session_expires_at: '2026-11-18T20:00:00Z',
      previous_login_at: null,
      functions: ['finance'],
      capacities: [],
      permissions: ['directory.read', 'shareholders.register'],
      passkey_count: 2,
      passkey_required: false,
      second_passkey_required: false,
      bootstrap_review_pending: false,
    }),
  )
  await page.route('**/api/directory', (route) => json(route, 200, { people: [] }))
  await page.route('**/api/departments', (route) => json(route, 200, { departments: [] }))
  await page.route('**/api/people/signup-links', (route) =>
    json(route, 201, { url: `/inscription/${TOKEN}`, expires_at: '2026-11-25T10:00:00Z' }),
  )
  await page.goto('/directory')
  await page.getByTestId('signup-link-new').click()
  await page.getByTestId('signup-link').getByRole('button', { name: 'Créer le lien' }).click()
  await expect(page.getByTestId('signup-link-url').locator('input')).toHaveValue(
    new RegExp(`/inscription/${TOKEN}$`),
  )
})

test('the technical admin registers an employee, who gets an invitation', async ({ page }) => {
  let sent: unknown = null
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-18T17:00:00Z' }),
  )
  await page.route('**/api/me', (route) =>
    json(route, 200, {
      connected_at: '2026-11-18T08:00:00Z',
      session_expires_at: '2026-11-18T20:00:00Z',
      previous_login_at: null,
      functions: ['technical_admin'],
      capacities: [],
      permissions: ['directory.read', 'employees.register'],
      passkey_count: 2,
      passkey_required: false,
      second_passkey_required: false,
      bootstrap_review_pending: false,
    }),
  )
  await page.route('**/api/directory', (route) => json(route, 200, { people: [] }))
  await page.route('**/api/departments', (route) =>
    json(route, 200, {
      departments: [{ id: 'd-1', code: 'ops', name: 'Opérations', active: true }],
    }),
  )
  await page.route('**/api/people/employees', (route) => {
    sent = route.request().postDataJSON()
    return json(route, 201, { user_id: 'u-9', invited: true })
  })
  await page.goto('/directory')
  await expect(page.getByTestId('signup-link-new')).toHaveCount(0)
  await page.getByTestId('employee-new').click()
  const form = page.getByTestId('employee-form')
  await form.locator('input[name=given_name]').fill('Noé')
  await form.locator('input[name=family_name]').fill('Inventé')
  await form.locator('input[name=email]').fill('noe.invente@example.org')
  await form.locator('select[name=department_id]').selectOption('d-1')
  await form.getByRole('button', { name: 'Inscrire et inviter' }).click()
  await expect(page.getByTestId('employee-done')).toContainText('invitation')
  expect(sent).toEqual({
    given_name: 'Noé',
    family_name: 'Inventé',
    email: 'noe.invente@example.org',
    department_id: 'd-1',
  })
})
