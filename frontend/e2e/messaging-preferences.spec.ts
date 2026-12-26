// Messagerie : préférences gardées dans le compte (porteur, 23/12/2026) et menus de l'en-tête.
// Le serveur (chacun les siennes, valeurs refusées) est vérifié par test_messaging_comfort.py.
import { expect, test, type Page } from '@playwright/test'

import { ME, message, OTHER, OVERVIEW, signIn, TEAM } from './messaging.ts'

const LINE = '00000000-0000-4000-8000-0000000000aa'
const talk = {
  id: LINE,
  kind: 'direct',
  name: null,
  named: false,
  team_id: null,
  general: false,
  person_id: OTHER,
  last: {
    author_id: OTHER,
    excerpt: 'Bonjour Awa',
    has_files: false,
    has_card: false,
    at: '2026-12-23T08:00:00Z',
  },
  unread: 0,
  mentions: 0,
  marked_unread: false,
  pinned: false,
  private: false,
  closed: false,
  hidden: false,
  notify: 'all',
}

async function open(page: Page, choices: object = {}, refused = false) {
  let kept = { ...OVERVIEW.preferences, ...choices }
  const saved: object[] = []
  const written: unknown[] = []
  await signIn(page, OVERVIEW)
  await page.route('**/api/messaging', (route) =>
    route.fulfill({ json: { ...OVERVIEW, preferences: kept, conversations: [talk] } }),
  )
  await page.route('**/api/messaging/preferences', (route) => {
    const change = route.request().postDataJSON() as object
    saved.push(change)
    if (refused) return route.fulfill({ status: 503, json: {} })
    kept = { ...kept, ...change }
    return route.fulfill({ json: { status: 'done' } })
  })
  await page.route(`**/api/messaging/conversations/${LINE}`, (route) =>
    route.fulfill({
      json: {
        participants: [ME, OTHER],
        can_write: true,
        can_delete: true,
        why_not: null,
        can_change: false,
        can_pin: true,
        can_close: false,
        owners: [],
        calls: [],
        pinned: [],
        banner: null,
        can_banner: false,
        can_remove_banner: false,
        department_id: null,
        tabs: [],
        shared: null,
      },
    }),
  )
  await page.route(`**/api/messaging/conversations/${LINE}/**`, (route) => {
    if (route.request().method() === 'GET')
      return route.fulfill({
        json: {
          messages: [message('m-1', 1, 'Bonjour Awa')],
          has_older: false,
          has_newer: false,
        },
      })
    if (!route.request().url().endsWith('/messages')) return route.fulfill({ json: {} })
    written.push(route.request().postDataJSON())
    return route.fulfill({ status: 201, json: message('m-2', 2, 'Reçu') })
  })
  return { saved, written }
}

async function openPreferences(page: Page) {
  await page.getByTestId('messaging-more').click()
  await page.getByTestId('messaging-more-preferences').click()
  await expect(page.getByTestId('messaging-preferences')).toBeVisible()
}

test('a choice is kept in the account and comes back after a reload', async ({ page }) => {
  const { saved } = await open(page)
  await page.goto('/messagerie')
  await openPreferences(page)
  await page.getByTestId('preference-density-compact').check()
  await page.getByTestId('preference-enter-line').check()
  await page.getByTestId('preference-opening-newest').check()
  await page.getByTestId('preference-excerpt').click()
  await expect
    .poll(() => saved)
    .toEqual([
      { density: 'compact' },
      { enter_sends: false },
      { opening: 'newest' },
      { show_excerpt: false },
    ])
  expect(await page.evaluate(() => JSON.stringify(localStorage))).not.toContain('density')
  await page.reload()
  await openPreferences(page)
  await expect(page.getByTestId('preference-density-compact')).toBeChecked()
  await expect(page.getByTestId('preference-enter-line')).toBeChecked()
  await expect(page.getByTestId('preference-excerpt')).toHaveAttribute('aria-checked', 'false')
})

test('a choice the server did not keep comes back to the previous one', async ({ page }) => {
  await open(page, {}, true)
  await page.goto('/messagerie')
  await openPreferences(page)
  await page.getByTestId('preference-density-compact').click()
  await expect(page.getByTestId('messaging-preferences').getByRole('alert')).toBeVisible()
  await expect(page.getByTestId('preference-density-airy')).toBeChecked()
})

for (const sends of [true, false])
  test(`Enter fits the device, ${sends ? 'usual choice' : 'new line chosen'}`, async ({
    page,
    isMobile,
  }) => {
    const { written } = await open(page, { enter_sends: sends })
    await page.goto(`/messagerie#${LINE}`)
    const field = page.getByTestId('message-field')
    await field.click()
    await page.keyboard.type('Bonjour')
    await page.keyboard.press('Enter')
    if (sends && !isMobile) {
      await expect.poll(() => written.length).toBe(1)
      return
    }
    // À la ligne : rien ne part, puis le bouton envoie.
    await page.keyboard.type('Marc')
    await page.waitForTimeout(300)
    expect(written).toHaveLength(0)
    await page.getByTestId('message-send').click()
    await expect.poll(() => written.length).toBe(1)
    expect(JSON.stringify(written[0])).toMatch(/Bonjour\\n+Marc/)
  })

test('sections fold, and stay folded', async ({ page }) => {
  const { saved } = await open(page)
  await page.goto('/messagerie')
  const fold = page.getByTestId('fold-talks')
  await expect(page.getByText('Bonjour Awa')).toBeVisible()
  await fold.click()
  await expect(fold).toHaveAttribute('aria-expanded', 'false')
  await expect(page.getByText('Bonjour Awa')).toHaveCount(0)
  await expect.poll(() => saved).toEqual([{ folded: ['talks'] }])
  await page.reload()
  await expect(fold).toHaveAttribute('aria-expanded', 'false')
})

test('everything is marked as read from the menu', async ({ page }) => {
  await open(page)
  let asked = 0
  await page.route('**/api/messaging/read', (route) => {
    asked += 1
    return route.fulfill({ json: { status: 'done' } })
  })
  await page.goto('/messagerie')
  await page.getByTestId('messaging-more').click()
  await page.getByTestId('messaging-more-read').click()
  await expect.poll(() => asked).toBe(1)
})

test('the pencil offers a message, a channel or a team', async ({ page }) => {
  await open(page)
  const team = {
    id: TEAM,
    kind: 'shared',
    name: 'Lancement',
    color: 'teal',
    logo: null,
    closed: false,
    can_add_channel: true,
    owner: true,
    can_manage: true,
    can_leave: false,
    members_create: true,
    members_call: true,
    members: [ME, OTHER],
    owners: [ME],
    rule: null,
    by_rule: [],
    can_change_rule: true,
    can_exclude: false,
    excludable: [],
  }
  await page.route('**/api/messaging', (route) =>
    route.fulfill({ json: { ...OVERVIEW, teams: [team] } }),
  )
  await page.goto('/messagerie')
  for (const mode of ['people', 'team']) {
    await page.getByTestId('open-new').click()
    await page.getByTestId(`open-new-${mode}`).click()
    await expect(page.getByTestId(`new-${mode}`)).toBeChecked()
    await page.getByTestId('dialog-close').click()
  }
  // Un canal se crée dans son équipe, jamais d'ici.
  await page.getByTestId('open-new').click()
  await expect(page.getByTestId('open-new-people')).toBeVisible()
  await expect(page.getByTestId('open-new-channel')).toHaveCount(0)
  await page.getByTestId('open-new-people').click()
  await expect(page.getByTestId('new-channel')).toHaveCount(0)
})
