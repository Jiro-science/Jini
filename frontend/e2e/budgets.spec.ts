// Budgets mensuels par pôle (§6.C), API simulée : comparaison budget / réel et saisie par la
// finance. Les règles (qui saisit, qui voit, réel approuvé, alertes) : test_budgets.py.
import { expect, test, type Route } from '@playwright/test'

import { choose } from './forms.ts'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const LINES = [
  {
    department_id: 'd-1',
    department: 'Opérations',
    budget_xaf: '100000',
    spent_xaf: '60000',
    engaged_xaf: '30000',
    level: 'warning',
    days: [{ day: '2026-11-04', amount_xaf: '90000' }],
  },
  {
    department_id: 'd-2',
    department: 'Technique',
    budget_xaf: null,
    spent_xaf: '0',
    engaged_xaf: '0',
    level: 'none',
    days: [],
  },
]

// L'interface part du mois en cours : l'horloge le fixe.
test.beforeEach(({ page }) => page.clock.setFixedTime('2026-11-17T09:00:00'))

test('finance compares budgets with approved spending and sets one', async ({ page }) => {
  const posted: unknown[] = []
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-17T17:00:00Z' }),
  )
  await page.route('**/api/budgets**', (route) => {
    if (route.request().method() === 'POST') {
      posted.push(route.request().postDataJSON())
      return json(route, 201, {})
    }
    return json(route, 200, { month: '2026-11-01', lines: LINES, can_manage: true })
  })
  await page.goto('/budgets')
  await expect(page.getByTestId('budget-line')).toHaveCount(2)
  await expect(page.getByTestId('budget-line').first()).toHaveAttribute('data-level', 'warning')
  await expect(page.getByTestId('budget-line').first()).toContainText('90 %')
  // Reste : le budget moins le dépensé et l'engagé.
  await expect(page.getByTestId('budget-line').first()).toContainText(/10\s000/)
  await page.getByTestId('budget-new').click()
  const form = page.getByTestId('budget-form')
  await choose(form, 'department', 'd-2')
  await form.locator('input[name=amount]').fill('250 000')
  await form.locator('input[name=rationale]').fill('Recrutement prévu')
  await page.getByTestId('budget-submit').click()
  await expect.poll(() => posted.length).toBe(1)
  expect(posted[0]).toEqual({
    department_id: 'd-2',
    month: '2026-11-01',
    amount_xaf: '250000',
    rationale: 'Recrutement prévu',
  })
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow).toBeLessThanOrEqual(0)
})

test('a head sees the budgets without the form', async ({ page }) => {
  await page.route('**/api/budgets**', (route) =>
    json(route, 200, { month: '2026-11-01', lines: [LINES[0]], can_manage: false }),
  )
  await page.goto('/budgets')
  await expect(page.getByTestId('budget-line')).toHaveCount(1)
  await expect(page.getByTestId('budget-form')).toHaveCount(0)
})
