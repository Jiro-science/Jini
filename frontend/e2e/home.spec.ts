import { expect, test } from '@playwright/test'

test('home page shows the API as up', async ({ page }) => {
  await page.goto('/')

  await expect(page).toHaveTitle('Jini')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(page.getByTestId('api-status')).toHaveAttribute('data-status', 'up')
})

test('an unknown frontend route serves the app (React routing)', async ({ page }) => {
  const response = await page.goto('/some/unknown/page')

  expect(response?.status()).toBe(200)
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
})
