/// <reference lib="dom" />
// Parcours critique : connexion avec passkey (ticket #15, D25, ADR-0014, ADR-0019). Compte
// « e2e-passkey », réservé à ce test (service demo-account). La passkey est jouée par
// l'authentificateur virtuel de Chromium : celui de la machine n'est jamais sollicité.
import { expect, test, type CDPSession, type Page } from '@playwright/test'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const USERNAME = 'e2e-passkey'
const PASSWORD = process.env.JINI_DEMO_PASSWORD ?? 'Demo-Jini-local-1'

// La clé privée de la passkey virtuelle survit entre deux lancements (pile locale conservée) ;
// jamais versionnée (.gitignore). Son compteur de signatures est mis à jour après chaque
// connexion : Zitadel refuse un compteur qui recule (clé clonée).
const STATE_FILE = join(dirname(fileURLToPath(import.meta.url)), '.state', 'passkey-e2e.json')

type Credential = {
  credentialId: string
  isResidentCredential: boolean
  rpId?: string
  privateKey: string
  userHandle?: string
  signCount: number
}

function readCredential(): Credential | undefined {
  try {
    return JSON.parse(readFileSync(STATE_FILE, 'utf-8')) as Credential
  } catch {
    return undefined
  }
}

function saveCredential(credential: Credential): void {
  mkdirSync(dirname(STATE_FILE), { recursive: true })
  writeFileSync(STATE_FILE, JSON.stringify(credential))
}

async function newDevice(cdp: CDPSession): Promise<string> {
  const { authenticatorId } = await cdp.send('WebAuthn.addVirtualAuthenticator', {
    options: {
      protocol: 'ctap2',
      transport: 'internal',
      hasResidentKey: true,
      hasUserVerification: true,
      isUserVerified: true,
      automaticPresenceSimulation: true,
    },
  })
  return authenticatorId
}

async function virtualAuthenticator(page: Page): Promise<[CDPSession, string]> {
  const cdp = await page.context().newCDPSession(page)
  await cdp.send('WebAuthn.enable')
  const authenticatorId = await newDevice(cdp)
  const saved = readCredential()
  if (saved) await cdp.send('WebAuthn.addCredential', { authenticatorId, credential: saved })
  return [cdp, authenticatorId]
}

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

// Un compte neuf lit d'abord la bienvenue, qui couvre la page.
async function readWelcome(page: Page) {
  const welcome = page.getByTestId('welcome')
  await expect(welcome).toBeVisible()
  const done = page.getByTestId('welcome-done')
  while (!(await done.isVisible())) await page.getByTestId('welcome-next').click()
  await done.click()
  await expect(welcome).toHaveCount(0)
}

test('user signs in with a passkey', async ({ page }) => {
  // Deux connexions et deux enregistrements chez Zitadel.
  test.setTimeout(60_000)
  const [cdp, authenticatorId] = await virtualAuthenticator(page)

  await page.goto('/account')
  await page.getByTestId('sign-in-link').click()
  await expect(page).toHaveURL(/^http:\/\/auth\.localhost:8080\/ui\/v2\/login\//)
  await fillAndSubmit(page, 'loginName', USERNAME)

  // Passkey déjà enregistrée : Zitadel la demande aussitôt, sans mot de passe, et
  // l'authentificateur virtuel répond seul. Sinon (première fois), on l'enregistre.
  const passwordField = page.locator('input[name=password]')
  await expect(page.getByTestId('home').or(passwordField)).toBeVisible()
  if (await passwordField.isVisible()) {
    await fillAndSubmit(page, 'password', PASSWORD)
    await page.waitForURL(/\/mfa\/set/)
    // Zitadel ne propose ici que les seconds facteurs : la passkey a sa propre page.
    await page.goto(page.url().replace('/mfa/set', '/passkey/set'))
    await page.locator('button[type=submit]').click()
  }

  await expect(page.getByTestId('home')).toBeVisible()
  await page.goto('/account')
  await expect(page.getByTestId('signed-in')).toBeVisible()
  const { credentials } = await cdp.send('WebAuthn.getCredentials', { authenticatorId })
  expect(credentials).toHaveLength(1)
  saveCredential(credentials[0])
  // Aucun rôle sensible pour ce compte : pas de demande de passkey affichée.
  await expect(page.getByTestId('passkey-required')).toHaveCount(0)

  // Un second appareil (ADR-0065), qui ne connaît pas la première passkey, puis ouvre Jini seul.
  // Pile neuve seulement : une pile conservée gagnerait une passkey à chaque lancement.
  if (!process.env.CI) return
  const guide = await page.request.get('/api/guide')
  const { notice } = (await guide.json()) as { notice: { acknowledged: boolean } }
  if (!notice.acknowledged) await readWelcome(page)
  await cdp.send('WebAuthn.removeVirtualAuthenticator', { authenticatorId })
  const second = await newDevice(cdp)
  await page.getByTestId('add-device-button').click()
  await page.getByTestId('device-this').click()
  const setup = await page.getByTestId('passkey-setup-link').getAttribute('href')
  // Dans cet onglet : l'authentificateur virtuel n'existe pas dans un autre.
  await page.goto(setup ?? '')
  await page.locator('button[type=submit]').click()
  await expect(page.getByTestId('device-added')).toBeVisible()
  expect(
    (await cdp.send('WebAuthn.getCredentials', { authenticatorId: second })).credentials,
  ).toHaveLength(1)

  await page.getByTestId('sign-out-button').click()
  await page.waitForURL('/')
  await page.context().clearCookies()
  await page.goto('/account')
  await page.getByTestId('sign-in-link').click()
  await fillAndSubmit(page, 'loginName', USERNAME)
  await expect(page.getByTestId('home')).toBeVisible()
})
