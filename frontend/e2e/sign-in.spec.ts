/// <reference lib="dom" />
// Parcours critique : connexion via Zitadel (mot de passe + second facteur), page « Mon compte »,
// déconnexion (ticket #11). Pile complète ; compte « e2e », réservé aux tests (service
// demo-account) : il n'a jamais d'autre facteur que le TOTP enregistré ici.
import { expect, test } from '@playwright/test'

import { signInAtZitadel } from './zitadel.ts'

test('user signs in with Zitadel and lands on the home page', async ({ page }) => {
  // Le TOTP impose d'attendre la période suivante (jusqu'à 30 s) entre deux codes.
  test.setTimeout(90_000)
  await page.goto('/account')
  await expect(page.getByTestId('signed-out')).toBeVisible()

  await page.getByTestId('sign-in-link').click()
  await signInAtZitadel(page)

  // Après la connexion, on arrive sur l'accueil.
  await expect(page).toHaveURL('/')
  await expect(page.getByTestId('home')).toBeVisible()
  await page.goto('/account')
  await expect(page.getByTestId('signed-in')).toBeVisible()
  // Menu filtré par les permissions : « Mon compte » et l'annuaire pour toute session valide ;
  // la gestion des pôles est réservée au Président (#20).
  const toggle = page.getByTestId('menu-toggle')
  if (await toggle.isVisible()) await toggle.click()
  await expect(page.getByTestId('nav-menu-account')).toBeVisible()
  await expect(page.getByTestId('nav-menu-departments')).toHaveCount(0)
  await page.getByTestId('nav-menu-directory').click()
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
