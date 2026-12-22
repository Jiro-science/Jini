// Connexion du compte de test « e2e » sur la page de Zitadel (mot de passe + TOTP), partagée par
// les parcours qui ont besoin d'une session réelle.
import { expect, type Page } from '@playwright/test'

import { freshCode, readSecret, saveSecret } from './totp.ts'

const PASSWORD = process.env.JINI_DEMO_PASSWORD ?? 'Demo-Jini-local-1'

// La page de Zitadel est une application React : une saisie faite avant qu'elle soit prête est
// perdue. On ressaisit jusqu'à ce que le bouton d'envoi s'active.
async function fillAndSubmit(page: Page, field: string, value: string) {
  const submit = page.locator('button[type=submit]')
  await expect(async () => {
    await page.locator(`input[name=${field}]`).fill(value)
    await expect(submit).toBeEnabled({ timeout: 1_000 })
  }).toPass()
  await submit.click()
}

export async function signInAtZitadel(page: Page, user = 'e2e') {
  await expect(page).toHaveURL(/^http:\/\/auth\.localhost:8080\/ui\/v2\/login\//)
  await fillAndSubmit(page, 'loginName', user)
  await fillAndSubmit(page, 'password', PASSWORD)
  await page.waitForURL(/\/(mfa\/set|otp\/time-based)/)

  if (page.url().includes('/mfa/set')) {
    // Première connexion : le second facteur est obligatoire, on enregistre un TOTP.
    await page.locator('a[href*="/otp/time-based/set"]').click()
    await page.waitForURL(/\/otp\/time-based\/set/)
    const link = await page.locator('a[href^="otpauth://"]').getAttribute('href')
    const secret = new URL(link ?? '').searchParams.get('secret')
    if (!secret) throw new Error('TOTP secret not found')
    saveSecret(secret, user)
  }
  const secret = readSecret(user)
  if (!secret) throw new Error('Unknown TOTP secret for the demo account')
  // Retour dans Jini : la notice et la visite de première connexion (#23) s'affichent tant que
  // le compte n'a pas lu la version en vigueur ; on les parcourt jusqu'au bout.
  const guide = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/guide')
  // Après l'enregistrement, Zitadel vérifie le nouveau facteur avec un second code : un code ne
  // sert qu'une fois, freshCode attend donc la période suivante.
  for (let attempt = 0; attempt < 2 && page.url().includes('/otp/time-based'); attempt++) {
    const otpPage = page.url()
    await fillAndSubmit(page, 'code', await freshCode(secret, user))
    await page.waitForURL((url) => url.href !== otpPage)
  }
  const body: unknown = await (await guide).json()
  const acknowledged =
    typeof body === 'object' &&
    body !== null &&
    'notice' in body &&
    (body.notice as { acknowledged?: boolean }).acknowledged === true
  if (!acknowledged) {
    const welcome = page.getByTestId('welcome')
    await expect(welcome).toBeVisible()
    while (await page.getByTestId('welcome-next').isVisible()) {
      await page.getByTestId('welcome-next').click()
    }
    await page.getByTestId('welcome-done').click()
    await expect(welcome).toHaveCount(0)
  }
}
