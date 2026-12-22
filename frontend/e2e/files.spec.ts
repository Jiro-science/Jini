/// <reference lib="dom" />
// Parcours critique : un justificatif téléversé depuis le téléphone ou l'ordinateur, puis ouvert
// par un lien temporaire (#21, SPEC §4.7, RG-19). Pile complète, stockage réel (RustFS). Un
// fichier piégé (exécutable nommé .pdf) est refusé.
import { expect, test } from '@playwright/test'

import { signInAtZitadel } from './zitadel.ts'

// Plus petit PNG valide (1 × 1 pixel).
const PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
  'base64',
)

test('a receipt is uploaded, listed, then opened through a temporary link', async ({ page }) => {
  // Le TOTP impose d'attendre la période suivante (jusqu'à 30 s) entre deux codes.
  test.setTimeout(90_000)
  await page.goto('/account')
  await page.getByTestId('sign-in-link').click()
  await signInAtZitadel(page)
  await expect(page.getByTestId('home')).toBeVisible()
  await page.goto('/account')
  await expect(page.getByTestId('signed-in')).toBeVisible()

  await page.getByTestId('account-files').getByRole('link').click()
  await expect(page).toHaveURL('/files')
  const name = `recu-${Date.now()}.png`
  await page.getByTestId('file-input').setInputFiles({
    name,
    mimeType: 'image/png',
    buffer: PNG,
  })
  const row = page.getByTestId('file').filter({ hasText: name })
  await expect(row).toContainText('PNG')

  // Fichier piégé : un exécutable déguisé en PDF est refusé, rien n'est ajouté.
  const count = await page.getByTestId('file').count()
  await page.getByTestId('file-input').setInputFiles({
    name: 'facture.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.concat([Buffer.from('MZ'), Buffer.alloc(64)]),
  })
  await expect(page.getByTestId('file-error')).toBeVisible()
  await expect(page.getByTestId('file')).toHaveCount(count)

  // Ouverture : lien à usage unique, servi avec le type vérifié et sans mise en cache.
  // Dans un onglet à part : l'application installée garde Jini ouvert.
  const download = page
    .context()
    .waitForEvent('response', (r) => r.url().includes('/api/files/download/'))
  await row.getByRole('button').click()
  const response = await download
  await expect(page).toHaveURL(/\/files$/)
  expect(response.status()).toBe(200)
  expect(response.headers()['content-type']).toBe('image/png')
  expect(response.headers()['cache-control']).toBe('no-store')
  expect(Buffer.from(await response.body()).equals(PNG)).toBe(true)
  // Le même lien ne sert pas deux fois.
  const again = await page.request.get(response.url())
  expect(again.status()).toBe(404)
})
