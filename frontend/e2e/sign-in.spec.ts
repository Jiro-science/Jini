/// <reference lib="dom" />
// Parcours critique : connexion via Zitadel (mot de passe + second facteur), page « Mon compte »,
// déconnexion (ticket #11). Pile complète ; compte « e2e », réservé aux tests (service
// demo-account) : il n'a jamais d'autre facteur que le TOTP enregistré ici.
import { expect, test, type Page } from '@playwright/test'

import { freshCode, readSecret, saveSecret } from './totp.ts'

const USERNAME = 'e2e'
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

async function signInAtZitadel(page: Page) {
  await expect(page).toHaveURL(/^http:\/\/auth\.localhost:8080\/ui\/v2\/login\//)
  await fillAndSubmit(page, 'loginName', USERNAME)
  await fillAndSubmit(page, 'password', PASSWORD)
  await page.waitForURL(/\/(mfa\/set|otp\/time-based)/)

  if (page.url().includes('/mfa/set')) {
    // Première connexion : le second facteur est obligatoire, on enregistre un TOTP.
    await page.locator('a[href*="/otp/time-based/set"]').click()
    await page.waitForURL(/\/otp\/time-based\/set/)
    const link = await page.locator('a[href^="otpauth://"]').getAttribute('href')
    const secret = new URL(link ?? '').searchParams.get('secret')
    if (!secret) throw new Error('TOTP secret not found')
    saveSecret(secret)
  }
  const secret = readSecret()
  if (!secret) throw new Error('Unknown TOTP secret for the demo account')
  // Après l'enregistrement, Zitadel vérifie le nouveau facteur avec un second code : un code ne
  // sert qu'une fois, freshCode attend donc la période suivante.
  for (let attempt = 0; attempt < 2 && page.url().includes('/otp/time-based'); attempt++) {
    const otpPage = page.url()
    await fillAndSubmit(page, 'code', await freshCode(secret))
    await page.waitForURL((url) => url.href !== otpPage)
  }
}

test('user signs in with Zitadel and lands on the account page', async ({ page }) => {
  // Le TOTP impose d'attendre la période suivante (jusqu'à 30 s) entre deux codes.
  test.setTimeout(90_000)
  await page.goto('/account')
  await expect(page.getByTestId('signed-out')).toBeVisible()

  await page.getByTestId('sign-in-link').click()
  await signInAtZitadel(page)

  await expect(page).toHaveURL('/account')
  await expect(page.getByTestId('signed-in')).toBeVisible()
  // Menu filtré par les permissions : « Mon compte » et l'annuaire pour toute session valide ;
  // la gestion des pôles est réservée au Président (#20).
  await expect(page.getByTestId('menu-account')).toBeVisible()
  await expect(page.getByTestId('menu-departments')).toHaveCount(0)
  await page.getByTestId('menu-directory').click()
  await expect(page.getByTestId('org-chart')).toBeVisible()
  await expect(page.getByTestId('directory-person').first()).toBeVisible()
  await page.goto('/account')
  await expect(page.getByTestId('signed-in')).toBeVisible()

  // Aucun jeton n'atteint le navigateur : le cookie de session est inaccessible au JavaScript,
  // et rien n'est rangé dans le stockage de la page.
  const visible = await page.evaluate(() => ({
    cookies: document.cookie,
    local: Object.keys(localStorage).length,
    session: Object.keys(sessionStorage).length,
  }))
  expect(visible).toEqual({ cookies: '', local: 0, session: 0 })
  const cookie = (await page.context().cookies()).find((c) => c.name === '__Host-jini_session')
  expect(cookie).toMatchObject({ httpOnly: true, secure: true, sameSite: 'Lax', path: '/' })

  // Déconnexion : la session Jini puis celle de Zitadel sont fermées, sans autre question
  // (Jini désigne la session Zitadel par l'ID token qu'il garde côté serveur).
  await page.getByTestId('sign-out-button').click()
  await page.waitForURL('/')
  await page.goto('/account')
  await expect(page.getByTestId('signed-out')).toBeVisible()
})

test('API refuses unauthenticated access', async ({ request }) => {
  for (const path of ['/api/me', '/api/directory', '/api/departments']) {
    expect((await request.get(path)).status()).toBe(401)
  }
})
