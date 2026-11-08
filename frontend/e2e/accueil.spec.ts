import { expect, test } from '@playwright/test'

test("l'accueil affiche l'API opérationnelle", async ({ page }) => {
  await page.goto('/')

  await expect(page).toHaveTitle('Jini')
  await expect(page.getByRole('heading', { name: 'Jini' })).toBeVisible()
  await expect(page.getByTestId('etat-api')).toHaveText('Opérationnelle')
})

test("une route inconnue du frontend renvoie l'application (navigation React)", async ({
  page,
}) => {
  const reponse = await page.goto('/une/page/inconnue')

  expect(reponse?.status()).toBe(200)
  await expect(page.getByRole('heading', { name: 'Jini' })).toBeVisible()
})
