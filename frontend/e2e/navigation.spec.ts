// Passer d'une page à l'autre (#242, point 8), API simulée : rien ne se recharge, ce qui est déjà lu
// se remontre tout de suite, et rien ne reste d'un compte à l'autre.
import { expect, test, type Page } from '@playwright/test'

import { ACCOUNT, OVERVIEW, signIn } from './messaging.ts'

const file = (name: string) => ({
  id: name,
  name,
  kind: 'pdf',
  size_bytes: 1024,
  uploaded_at: '2026-12-20T09:00:00Z',
})

async function open(page: Page, path = '/files') {
  const server = { files: [file('ancien.pdf')], held: Promise.resolve(), asked: 0 }
  await signIn(page, OVERVIEW)
  await page.route('**/api/files', async (route) => {
    server.asked += 1
    await server.held
    await route.fulfill({ json: { files: server.files } })
  })
  await page.goto(path)
  // Disparaît si la page se recharge.
  await page.evaluate(() => Object.assign(window, { sameJini: true }))
  return server
}

const same = (page: Page) => page.evaluate(() => 'sameJini' in window)

/** Un lien du menu, là où il est sur cet écran. */
async function visit(page: Page, href: string) {
  const link = page.locator(`a[href="${href}"]:visible`).first()
  if (!(await link.isVisible())) await page.getByTestId('menu-toggle').click()
  await link.click()
}

test('a page opens without reloading Jini, and « back » returns', async ({ page }) => {
  await open(page)
  await expect(page.getByTestId('file')).toHaveCount(1)
  await visit(page, '/messagerie')
  await expect(page.getByTestId('messaging')).toBeVisible()
  await expect(page).toHaveURL(/\/messagerie$/)
  await expect(page).toHaveTitle(/Messagerie/)
  await page.goBack()
  await expect(page.getByTestId('file')).toHaveCount(1)
  expect(await same(page)).toBe(true)
})

test('what was read shows at once, then is updated', async ({ page }) => {
  const server = await open(page)
  await expect(page.getByTestId('file')).toHaveCount(1)
  await visit(page, '/messagerie')
  await expect(page.getByTestId('messaging')).toBeVisible()
  let answer = () => {}
  server.held = new Promise((resolve) => (answer = resolve))
  server.files = [file('ancien.pdf'), file('nouveau.pdf')]
  await page.goBack()
  // Le serveur n'a pas répondu.
  await expect(page.getByTestId('file')).toHaveCount(1)
  await expect(page.locator('.page-skeleton')).toHaveCount(0)
  answer()
  await expect(page.getByTestId('file')).toHaveCount(2)
})

test('a page half known is not shown half empty', async ({ page }) => {
  await signIn(page, OVERVIEW)
  const { held, release } = (() => {
    let release = () => {}
    return { held: new Promise<void>((resolve) => (release = resolve)), release: () => release() }
  })()
  await page.route('**/api/signatures', (route) =>
    route.fulfill({ json: { sent: [], to_sign: [], can_send: true } }),
  )
  await page.route('**/api/directory', async (route) => {
    await held
    await route.fulfill({ json: { people: [] } })
  })
  await page.goto('/signatures')
  await expect(page.getByRole('status', { name: 'Chargement', exact: true })).toBeVisible()
  release()
  await expect(page.locator('.page-skeleton')).toHaveCount(0)
})

test('a first reading shows the shape of the page', async ({ page }) => {
  let answer = () => {}
  const held = new Promise<void>((resolve) => (answer = resolve))
  await signIn(page, OVERVIEW)
  await page.route('**/api/files', async (route) => {
    await held
    await route.fulfill({ json: { files: [] } })
  })
  await page.goto('/files')
  await expect(page.getByRole('status', { name: 'Chargement', exact: true })).toBeVisible()
  await expect(page.getByRole('main')).not.toContainText('Chargement')
  answer()
  await expect(page.getByTestId('files-empty')).toBeVisible()
  await expect(page.locator('.page-skeleton')).toHaveCount(0)
})

test('nothing of an account is left after signing out', async ({ page, context }) => {
  await open(page)
  await expect(page.getByTestId('file')).toHaveCount(1)
  const other = await context.newPage()
  await open(other)
  await expect(other.getByTestId('file')).toHaveCount(1)

  // Une autre personne se connecte ensuite ; ses fichiers ne répondent pas encore.
  await page.route('**/api/auth/logout', (route) =>
    route.fulfill({ json: { logout_url: '/files' } }),
  )
  await page.route('**/api/auth/session', (route) => route.fulfill({ json: { csrf_token: 'x' } }))
  const never = new Promise<void>(() => {})
  for (const tab of [page, other]) {
    await tab.route('**/api/me', (route) =>
      route.fulfill({ json: { ...ACCOUNT, user_id: 'someone-else', given_name: 'Eli' } }),
    )
    await tab.route('**/api/files', () => never)
  }
  await page.getByTestId('me').click()
  await page.getByTestId('me-sign-out').click()
  // L'onglet d'à côté aussi se recharge.
  for (const tab of [page, other]) {
    // Pendant le rechargement, la page ne répond pas.
    await expect.poll(() => same(tab).catch(() => true)).toBe(false)
    await expect(tab.locator('.page-skeleton')).toBeVisible()
    await expect(tab.getByTestId('file')).toHaveCount(0)
  }
})
