/// <reference lib="dom" />
// Parcours critique : connexion via Zitadel (mot de passe + second facteur), page « Mon compte »,
// déconnexion (ticket #11). Pile complète avec le compte de démonstration (profil Compose « demo »).
import { expect, test, type Page } from '@playwright/test'

import { codeFrais, enregistrerSecret, lireSecret } from './totp.ts'

const IDENTIFIANT = 'demo'
const MOT_DE_PASSE = process.env.JINI_DEMO_PASSWORD ?? 'Demo-Jini-local-1'

// La page de Zitadel est une application React : une saisie faite avant qu'elle soit prête est
// perdue. On ressaisit jusqu'à ce que le bouton d'envoi s'active.
async function saisirPuisEnvoyer(page: Page, champ: string, valeur: string) {
  const envoyer = page.locator('button[type=submit]')
  await expect(async () => {
    await page.locator(`input[name=${champ}]`).fill(valeur)
    await expect(envoyer).toBeEnabled({ timeout: 1_000 })
  }).toPass()
  await envoyer.click()
}

async function seConnecterChezZitadel(page: Page) {
  await expect(page).toHaveURL(/^http:\/\/auth\.localhost:8080\/ui\/v2\/login\//)
  await saisirPuisEnvoyer(page, 'loginName', IDENTIFIANT)
  await saisirPuisEnvoyer(page, 'password', MOT_DE_PASSE)
  await page.waitForURL(/\/(mfa\/set|otp\/time-based)/)

  if (page.url().includes('/mfa/set')) {
    // Première connexion : le second facteur est obligatoire, on enregistre un TOTP.
    await page.locator('a[href*="/otp/time-based/set"]').click()
    await page.waitForURL(/\/otp\/time-based\/set/)
    const lien = await page.locator('a[href^="otpauth://"]').getAttribute('href')
    const secret = new URL(lien ?? '').searchParams.get('secret')
    if (!secret) throw new Error('Secret TOTP introuvable')
    enregistrerSecret(secret)
  }
  const secret = lireSecret()
  if (!secret) throw new Error('Secret TOTP du compte de démonstration inconnu')
  // Après l'enregistrement, Zitadel vérifie le nouveau facteur avec un second code : un code ne
  // sert qu'une fois, codeFrais attend donc la période suivante.
  for (let essai = 0; essai < 2 && page.url().includes('/otp/time-based'); essai++) {
    const page2fa = page.url()
    await saisirPuisEnvoyer(page, 'code', await codeFrais(secret))
    await page.waitForURL((url) => url.href !== page2fa)
  }
}

test('un utilisateur se connecte avec Zitadel et arrive sur « Mon compte »', async ({ page }) => {
  await page.goto('/compte')
  await expect(page.getByText("Vous n'êtes pas connecté.")).toBeVisible()

  await page.getByRole('link', { name: 'Se connecter' }).click()
  await seConnecterChezZitadel(page)

  await expect(page).toHaveURL('/compte')
  await expect(page.getByRole('heading', { name: 'Mon compte' })).toBeVisible()
  await expect(page.getByTestId('statut-connexion')).toHaveText('Vous êtes connecté.')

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

  // Déconnexion : la session Jini est fermée, puis celle de Zitadel (la page de Zitadel demande
  // de choisir le compte, Jini ne gardant pas l'ID token qui permettrait de le désigner).
  await page.getByRole('button', { name: 'Se déconnecter' }).click()
  await page.waitForURL(/\/ui\/v2\/login\/logout/)
  await page.getByText(IDENTIFIANT, { exact: true }).first().click()
  await page.waitForURL('/')
  await page.goto('/compte')
  await expect(page.getByText("Vous n'êtes pas connecté.")).toBeVisible()
})

test("l'API refuse l'accès non authentifié", async ({ request }) => {
  const reponse = await request.get('/api/me')

  expect(reponse.status()).toBe(401)
  expect(await reponse.json()).toEqual({ detail: 'Authentification requise.' })
})
