// Fluidité (#247), API simulée : ce qu'on fait se voit avant la réponse du serveur, et rien ne se perd
// si elle est mauvaise. Les vitesses sont mesurées par perf/budget.ts.
import { expect, test, type Page } from '@playwright/test'

import { answers } from '../perf/data.ts'
import { ACCOUNT, DETAIL, ME, message, openActions, OTHER, OVERVIEW, signIn } from './messaging.ts'

const talk = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`
const line = (n: number, more: object = {}) => ({
  id: talk(n),
  kind: 'group',
  name: `Conversation ${n}`,
  named: true,
  team_id: null as string | null,
  general: false,
  person_id: null,
  last: null,
  unread: 0,
  mentions: 0,
  marked_unread: false,
  pinned: false,
  private: false,
  closed: false,
  hidden: false,
  notify: 'all',
  ...more,
})
const FIRST = 1000

async function open(page: Page, lines = [line(FIRST)], messages = [message('m-1', 1, 'Bonjour')]) {
  await signIn(page, { ...OVERVIEW, conversations: lines })
  await page.route('**/api/messaging/conversations/*', (route) => route.fulfill({ json: DETAIL }))
  await page.route('**/api/messaging/conversations/*/messages**', (route) =>
    route.request().method() === 'GET'
      ? route.fulfill({ json: { messages, has_older: false, has_newer: false } })
      : route.fallback(),
  )
  await page.goto('/messagerie')
}

/** Une personne qui a aussi les dépenses dans son menu. */
async function signInWithMenu(page: Page) {
  await signIn(page, OVERVIEW)
  await page.route('**/api/me', (route) =>
    route.fulfill({
      json: {
        ...ACCOUNT,
        permissions: [...ACCOUNT.permissions, 'expenses.read'],
      },
    }),
  )
}

/** Une réponse retenue jusqu'à ce que le test la laisse partir. */
function gate() {
  let release = () => {}
  const held = new Promise<void>((resolve) => (release = resolve))
  return { held, release: () => release() }
}

test('a message shows before the server answers, then is confirmed', async ({ page }) => {
  const { held, release } = gate()
  await open(page)
  await page.route(`**/conversations/${talk(FIRST)}/messages`, async (route) => {
    if (route.request().method() !== 'POST') return route.fallback()
    await held
    return route.fulfill({ json: message('m-2', 2, 'Tout de suite', { author_id: ME }) })
  })
  await page.getByTestId('conversation').first().click()
  await page.getByTestId('message-field').click()
  await page.keyboard.type('Tout de suite')
  await page.getByTestId('message-send').click()
  const bubble = page.getByTestId('message').filter({ hasText: 'Tout de suite' })
  await expect(bubble.locator('[data-tick="sending"]')).toBeVisible()
  // Pas encore enregistré : aucune action possible dessus.
  await expect(bubble.getByTestId('message-more')).toHaveCount(0)
  release()
  await expect(bubble.locator('[data-tick="sent"]')).toBeVisible()
  await expect(bubble).toHaveCount(1)
})

test('a message sent while the conversation is read again stays', async ({ page, isMobile }) => {
  test.skip(isMobile, 'une seule colonne : la liste se quitte')
  await open(page, [line(FIRST), line(FIRST + 1)])
  const rows = page.getByTestId('conversation')
  await rows.first().click()
  await expect(page.getByTestId('message')).toHaveCount(1)
  await rows.nth(1).click()
  await expect(page.getByTestId('thread')).toHaveAccessibleName(`Conversation ${FIRST + 1}`)
  // La relecture, partie avant l'envoi, ne connaît pas ce message.
  const { held, release } = gate()
  await page.route(`**/conversations/${talk(FIRST)}/messages**`, async (route) => {
    if (route.request().method() === 'POST')
      return route.fulfill({ json: message('m-2', 2, 'Très vite', { author_id: ME }) })
    await held
    return route.fulfill({
      json: { messages: [message('m-1', 1, 'Bonjour')], has_older: false, has_newer: false },
    })
  })
  await rows.first().click()
  await page.getByTestId('message-field').click()
  await page.keyboard.type('Très vite')
  await page.getByTestId('message-send').click()
  const mine = page.getByTestId('message').filter({ hasText: 'Très vite' })
  await expect(mine.locator('[data-tick="sent"]')).toBeVisible()
  release()
  await page.waitForTimeout(300)
  await expect(mine).toHaveCount(1)
})

test('messages that did not leave come back together, in order', async ({ page }) => {
  const { held, release } = gate()
  await open(page)
  await page.route(`**/conversations/${talk(FIRST)}/messages`, async (route) => {
    if (route.request().method() !== 'POST') return route.fallback()
    await held
    return route.fulfill({ status: 503, json: {} })
  })
  await page.getByTestId('conversation').first().click()
  for (const text of ['Un', 'Deux']) {
    await page.getByTestId('message-field').click()
    await page.keyboard.type(text)
    await page.getByTestId('message-send').click()
  }
  await expect(page.locator('[data-tick="sending"]')).toHaveCount(2)
  release()
  await expect(page.getByTestId('thread-failure')).toBeVisible()
  await expect(page.locator('[data-tick="sending"]')).toHaveCount(0)
  await expect(page.getByTestId('message-field')).toHaveText(/Un\s*Deux/)
})

test('a reaction shows at once, and goes away if it is refused', async ({ page }) => {
  const { held, release } = gate()
  await open(page)
  await page.route('**/api/messaging/messages/m-1/reaction', async (route) => {
    await held
    await route.fulfill({ status: 503, json: {} })
  })
  await page.route('**/api/messaging/messages/m-1', (route) =>
    route.fulfill({ json: message('m-1', 1, 'Bonjour') }),
  )
  await page.getByTestId('conversation').first().click()
  await openActions(page.getByTestId('message').first())
  await page.getByTestId('react-heart').click()
  await expect(page.getByTestId('reaction-heart')).toHaveText(/1/)
  release()
  await expect(page.getByTestId('thread-failure')).toBeVisible()
  await expect(page.getByTestId('reaction-heart')).toHaveCount(0)
})

test('two thousand conversations: only what is near the screen is drawn', async ({ page }) => {
  await open(
    page,
    Array.from({ length: 2000 }, (_, n) => line(FIRST + n)),
  )
  const rows = page.getByTestId('conversation')
  await expect(rows.first()).toBeVisible()
  expect(await rows.count()).toBeLessThan(200)
  const list = page.locator('.conversations-list')
  // La suite arrive en descendant, jusqu'à la dernière.
  await list.evaluate(async (element) => {
    const limit = performance.now() + 20_000
    while (element.querySelector('.more-below') && performance.now() < limit) {
      element.scrollTo(0, element.scrollHeight)
      await new Promise(requestAnimationFrame)
    }
    element.scrollTo(0, element.scrollHeight)
  })
  await expect(rows).toHaveCount(2000)
  await expect(rows.last()).toBeInViewport()
})

test('a page is replaced by the next one, never by an empty one', async ({ page }) => {
  const { held, release } = gate()
  await signInWithMenu(page)
  await page.route('**/api/expenses', async (route) => {
    await held
    await route.fulfill({ json: answers('/api/expenses') })
  })
  await page.goto('/messagerie')
  await expect(page.getByTestId('messaging')).toBeVisible()
  // Compte chaque image où rien n'est à l'écran.
  await page.evaluate(() => {
    const seen = Object.assign(window, { blank: 0 })
    const look = () => {
      if (!document.querySelector('main')?.childElementCount) seen.blank += 1
      requestAnimationFrame(look)
    }
    look()
  })
  const link = page.locator('a[href="/expenses"]:visible').first()
  if (!(await link.isVisible())) await page.getByTestId('menu-toggle').click()
  await link.click()
  setTimeout(release, 200)
  await expect(page.getByTestId('expense').first()).toBeVisible()
  expect(await page.evaluate(() => (window as unknown as { blank: number }).blank)).toBe(0)
})

test('« back » returns to the same height, with the same choices', async ({ page }) => {
  await signInWithMenu(page)
  await page.route('**/api/expenses', (route) => route.fulfill({ json: answers('/api/expenses') }))
  await page.goto('/expenses')
  await expect(page.getByTestId('expense').first()).toBeVisible()
  await page.evaluate(() => scrollTo(0, 900))
  await expect.poll(() => page.evaluate(() => scrollY)).toBeGreaterThan(400)
  const height = await page.evaluate(() => scrollY)
  await page.evaluate(() => {
    const link = document.querySelector<HTMLAnchorElement>('a[href="/messagerie"]')
    link?.click()
  })
  await expect(page.getByTestId('messaging')).toBeVisible()
  await page.goBack()
  await expect(page.getByTestId('expense').first()).toBeVisible()
  await expect.poll(() => page.evaluate(() => scrollY)).toBeGreaterThan(height - 5)
  expect(await page.evaluate(() => scrollY)).toBeLessThan(height + 5)
})

test('stopping on a link prepares its page, without keeping the session alive', async ({
  page,
  isMobile,
}) => {
  test.skip(isMobile, 'pas de souris')
  await signInWithMenu(page)
  const asked: (string | undefined)[] = []
  await page.route('**/api/expenses', (route) => {
    asked.push(route.request().headers()['x-jini-passive'])
    return route.fulfill({ json: { expenses: [], can_create: false } })
  })
  await page.goto('/messagerie')
  await expect(page.getByTestId('messaging')).toBeVisible()
  expect(asked).toEqual([])
  await page.locator('a[href="/expenses"]:visible').first().hover()
  await expect.poll(() => asked).toEqual(['1'])
})

test('nothing is prepared for someone who saves data', async ({ page, isMobile }) => {
  test.skip(isMobile, 'pas de souris')
  await page.addInitScript(() =>
    Object.defineProperty(navigator, 'connection', { value: { saveData: true } }),
  )
  await signInWithMenu(page)
  const asked: string[] = []
  page.on('request', (request) => asked.push(new URL(request.url()).pathname))
  await page.goto('/messagerie')
  await expect(page.getByTestId('messaging')).toBeVisible()
  await page.locator('a[href="/expenses"]:visible').first().hover()
  // Plus que l'attente avant la préparation au repos.
  await page.waitForTimeout(2500)
  expect(asked.filter((path) => /^\/(api\/expenses|assets\/Expenses-)/.test(path))).toEqual([])
})

test('nothing of the API is stored on the device', async ({ page }) => {
  await open(page, [line(FIRST)])
  await page.getByTestId('conversation').first().click()
  await expect(page.getByTestId('message').first()).toBeVisible()
  const stored = await page.evaluate(async () => {
    const urls: string[] = []
    for (const name of await caches.keys())
      for (const request of await (await caches.open(name)).keys()) urls.push(request.url)
    return JSON.stringify([urls, { ...localStorage }, { ...sessionStorage }])
  })
  expect(stored).not.toContain('/api/')
  expect(stored).not.toContain('Bonjour')
  expect(stored).not.toContain(OTHER)
})
