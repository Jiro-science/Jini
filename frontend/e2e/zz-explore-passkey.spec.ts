/// <reference lib="dom" />
// Exploration temporaire (jamais fusionnée) : ajout d'une passkey depuis « Mon compte », pour voir
// chaque écran de Zitadel. Le test échoue exprès à la fin pour que le rapport soit publié.
import { expect, test } from '@playwright/test'

import { signInAtZitadel } from './zitadel.ts'

test('explore: adding a passkey from the account page', async ({ page }, info) => {
  test.setTimeout(150_000)
  const cdp = await page.context().newCDPSession(page)
  await cdp.send('WebAuthn.enable')
  await cdp.send('WebAuthn.addVirtualAuthenticator', {
    options: {
      protocol: 'ctap2',
      transport: 'internal',
      hasResidentKey: true,
      hasUserVerification: true,
      isUserVerified: true,
      automaticPresenceSimulation: true,
    },
  })
  await page.goto('/account')
  await page.getByTestId('sign-in-link').click()
  await signInAtZitadel(page)
  await page.waitForTimeout(1500)
  const shot = async (step: string) => {
    await info.attach(`${step} ${page.url()}`, {
      body: await page.screenshot({ fullPage: true }),
      contentType: 'image/png',
    })
    await info.attach(`${step} texte`, {
      body: (await page.locator('body').innerText()).slice(0, 2000),
      contentType: 'text/plain',
    })
  }
  await shot('00 après connexion')
  await page.goto('/account')
  await shot('01 mon compte')
  await page.goto('/api/me/passkeys/setup')
  await page.waitForTimeout(2500)
  await shot('02 page passkey de Zitadel')
  for (let step = 3; step < 10; step++) {
    const button = page
      .locator('button[type=submit], button:has-text("Continuer"), button:has-text("Continue")')
      .first()
    if (!(await button.isVisible().catch(() => false))) break
    await button.click()
    await page.waitForTimeout(2500)
    await shot(`0${step} après un clic`)
  }
  const credentials = await cdp
    .send('WebAuthn.getCredentials', {
      authenticatorId: (
        await cdp.send('WebAuthn.addVirtualAuthenticator', {
          options: { protocol: 'ctap2', transport: 'usb' },
        })
      ).authenticatorId,
    })
    .catch(() => null)
  await info.attach('fin', {
    body: JSON.stringify({ url: page.url(), credentials }),
    contentType: 'text/plain',
  })
  await page.goto('/account')
  await page.waitForTimeout(1500)
  await shot('99 retour sur mon compte')
  expect('exploration terminée', 'échec voulu pour publier le rapport').toBe('')
})
