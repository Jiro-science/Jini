// Une personne du jeu de démonstration, dans son propre navigateur, avec une vraie session.
import { expect, type Browser, type Page } from '@playwright/test'

import { signInAtZitadel } from '../zitadel.ts'

const STATE = new URL('../.state/', import.meta.url).pathname.replace(/^\/([A-Z]:)/, '$1')

export async function person(browser: Browser, user: string): Promise<Page> {
  const file = `${STATE}live-${user}.json`
  // La session du projet précédent (ordinateur) sert encore au suivant (téléphone).
  const context = await browser.newContext({ storageState: file }).catch(() => browser.newContext())
  const page = await context.newPage()
  await page.goto('/messagerie')
  await expect(
    page.getByTestId('messaging').or(page.getByTestId('messaging-signed-out')),
  ).toBeVisible()
  if (await page.getByTestId('messaging-signed-out').isVisible()) {
    await page.goto('/api/auth/login')
    await signInAtZitadel(page, user)
    await context.storageState({ path: file })
    await page.goto('/messagerie')
  }
  await expect(page.getByTestId('messaging')).toBeVisible()
  return page
}
