// « À faire pour moi » sur l'accueil (#22), API simulée : tâches et tableau de bord. Les tâches
// réelles (calculées depuis les circuits, périmètre) sont vérifiées par test_todo.py.
import { expect, test } from '@playwright/test'

test('the home page lists my tasks and my share of the capital', async ({ page }) => {
  await page.route('**/api/todo', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        tasks: [
          { kind: 'capital_validate', path: '/capital', resource_id: 'm-1', due_at: null },
          {
            kind: 'capital_oppose_possible',
            path: '/capital',
            resource_id: 'm-2',
            due_at: '2026-11-24T09:00:00Z',
          },
          {
            kind: 'vault_reading',
            path: '/coffre-fort',
            resource_id: 'd-1',
            due_at: '2026-12-31T00:00:00Z',
          },
        ],
        dashboard: { my_shares: 25, total_shares: 100 },
      }),
    }),
  )
  await page.goto('/')
  await expect(page.getByTestId('todo-task')).toHaveCount(3)
  // Une lecture se demande pour un jour : pas d'heure.
  await expect(page.getByTestId('todo-task').last().locator('.due')).not.toContainText(':')
  await expect(page.getByTestId('todo-task').first()).toHaveAttribute(
    'data-kind',
    'capital_validate',
  )
  await expect(page.getByTestId('dashboard-shares')).toContainText('25,00 %')
  await page.getByTestId('todo-task').first().getByRole('link').click()
  await expect(page).toHaveURL(/\/capital$/)
})

test('signed out, the home page stays simple', async ({ page }) => {
  await page.route('**/api/todo', (route) =>
    route.fulfill({ status: 401, contentType: 'application/json', body: '{"detail":"x"}' }),
  )
  await page.goto('/')
  await expect(page.getByTestId('todo')).toHaveCount(0)
  await expect(page.getByTestId('api-status')).toBeVisible()
})
