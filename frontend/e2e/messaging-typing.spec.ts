// « Est en train d'écrire » (SPEC §6.L), API et événements simulés : visible dans la discussion et
// dans la liste, à deux, en groupe ou dans un canal. Le serveur : test_messaging_*.
import { expect, test, type Page } from '@playwright/test'

import { ACCOUNT, ME, message, OTHER, OVERVIEW, signIn, TEAM } from './messaging.ts'

const DIRECT = '00000000-0000-4000-8000-0000000000d1'
const GROUP = '00000000-0000-4000-8000-0000000000d2'
const CHANNEL = '00000000-0000-4000-8000-0000000000d3'
const last = { excerpt: 'Bonjour', author_id: OTHER, at: '2026-12-23T08:00:00Z' }
const line = (id: string, kind: string, more: object) => ({
  id,
  kind,
  name: '',
  named: true,
  team_id: null,
  general: false,
  person_id: null,
  last: { ...last, has_files: false, has_card: false },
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

async function open(page: Page, id: string, onRead?: () => Promise<void>) {
  const told: string[] = []
  // Le flux du serveur, remplacé : le test dit lui-même ce qui arrive.
  await page.addInitScript(() => {
    class Stream extends EventTarget {
      static readonly CLOSED = 2
      readyState = 1
      onmessage: ((event: { data: string }) => void) | null = null
      onerror = null
      onopen: (() => void) | null = null
      constructor() {
        super()
        Object.assign(window, {
          deliver: (event: object) => this.onmessage?.({ data: JSON.stringify(event) }),
          reopen: () => this.onopen?.(),
        })
      }
      close() {}
    }
    Object.assign(window, { EventSource: Stream })
  })
  const team = { id: TEAM, name: 'Atelier', description: null, icon: null, color: null }
  await signIn(page, {
    ...OVERVIEW,
    teams: [{ ...team, member: true, owner: false, members: 2, everyone: false }],
    conversations: [
      line(DIRECT, 'direct', { name: 'Marc Ndong', person_id: OTHER }),
      line(GROUP, 'group', { name: 'Dépôt' }),
      line(CHANNEL, 'channel', { name: 'Général', team_id: TEAM, general: true }),
    ],
  })
  await page.route('**/api/messaging/conversations/**', async (route) => {
    const path = new URL(route.request().url()).pathname
    if (path.endsWith('/typing')) told.push(path)
    if (path.endsWith('/read')) await onRead?.()
    if (path.endsWith('/receipts')) return route.fulfill({ json: { arrived: 0, read: 0 } })
    if (path.endsWith('/messages'))
      return route.fulfill({
        json: {
          messages: [message('m-1', 1, 'Bonjour')],
          has_older: false,
          has_newer: false,
        },
      })
    if (route.request().method() !== 'GET') return route.fulfill({ json: { done: true } })
    return route.fulfill({
      json: {
        participants: [ME, OTHER],
        can_write: true,
        can_delete: true,
        why_not: null,
        can_change: true,
        can_pin: true,
        can_close: false,
        owners: [],
        calls: ['all'],
        pinned: [],
        banner: null,
        can_banner: false,
        can_remove_banner: false,
        department_id: null,
        tabs: [],
        shared: null,
      },
    })
  })
  await page.goto(`/messagerie#${id}`)
  await expect(page.getByTestId('message-field').first()).toBeVisible()
  return told
}

const deliver = (page: Page, event: object) =>
  page.evaluate((e) => (window as unknown as { deliver: (e: object) => void }).deliver(e), event)

test('typing shows in the open discussion, then goes away', async ({ page }) => {
  await open(page, DIRECT)
  await deliver(page, { kind: 'typing', conversation: DIRECT, by: OTHER })
  await expect(page.getByTestId('typing')).toContainText('Marc')
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/typing-${test.info().project.name}.png`,
    })
  await deliver(page, { kind: 'message', conversation: DIRECT, by: OTHER })
  await expect(page.getByTestId('typing')).toBeEmpty()
  await deliver(page, { kind: 'typing', conversation: DIRECT, by: OTHER })
  await expect(page.getByTestId('typing')).toContainText('Marc')
  // Plus rien n'est tapé : l'indication s'efface seule.
  await expect(page.getByTestId('typing')).toBeEmpty({ timeout: 8000 })
})

test('typing replaces the preview in the list, for the right discussion', async ({ page }) => {
  await open(page, DIRECT)
  // Au téléphone, la liste remplace la discussion.
  if (await page.getByTestId('thread-back').isVisible())
    await page.getByTestId('thread-back').click()
  await deliver(page, { kind: 'typing', conversation: GROUP, by: OTHER })
  await expect(page.getByTestId('conversation-typing')).toHaveCount(1)
  await expect(
    page
      .getByTestId('conversation')
      .filter({ hasText: 'Dépôt' })
      .getByTestId('conversation-typing'),
  ).toContainText('Marc')
  // Ma propre frappe, sur un autre appareil, ne m'est pas annoncée.
  await deliver(page, { kind: 'typing', conversation: DIRECT, by: ME })
  await expect(page.getByTestId('conversation-typing')).toHaveCount(1)
})

test('writing is told in a group and in a channel, once every few seconds', async ({ page }) => {
  for (const id of [GROUP, CHANNEL]) {
    const told = await open(page, id)
    await page.reload()
    await page.getByTestId('message-field').first().pressSequentially('Oui')
    await expect.poll(() => told.length).toBe(1)
    expect(told[0]).toContain(id)
  }
})

test('in a channel, one person writing is named, several are counted', async ({ page }) => {
  await open(page, CHANNEL)
  const third = '00000000-0000-4000-8000-0000000000e9'
  await deliver(page, { kind: 'typing', conversation: CHANNEL, by: OTHER })
  await expect(page.getByTestId('typing')).toHaveText('Marc Ndong écrit…')
  await deliver(page, { kind: 'typing', conversation: CHANNEL, by: third })
  await expect(page.getByTestId('typing')).toHaveText('2 personnes écrivent…')
})

test('ticks follow the readings told by the server, without reloading', async ({ page }) => {
  let read = 0
  await open(page, CHANNEL)
  await page.route('**/api/messaging/conversations/*/messages**', (route) =>
    route.fulfill({
      json: {
        messages: [message('m-9', 9, 'De moi', { author_id: ME })],
        has_older: false,
        has_newer: false,
      },
    }),
  )
  await page.route('**/api/messaging/conversations/*/receipts', (route) =>
    route.fulfill({ json: { arrived: 9, read } }),
  )
  await page.reload()
  const tick = page.getByTestId('message-seen')
  await expect(tick).toHaveAttribute('data-tick', 'arrived')
  read = 9
  await deliver(page, { kind: 'read', conversation: CHANNEL })
  await expect(tick).toHaveAttribute('data-tick', 'read')
})

test('reading an open channel lowers the count in the menu', async ({ page }) => {
  // Une lecture ne s'annonce qu'aux auteurs : la page doit relire le nombre d'elle-même.
  let waiting = 1
  let release = () => {}
  const held = new Promise<void>((resolve) => (release = resolve))
  await open(page, CHANNEL, async () => {
    await held
    waiting = 0
  })
  await page.route('**/api/me', async (route) => {
    const me = { ...ACCOUNT, user_id: ME }
    await route.fulfill({ json: me })
  })
  await page.route('**/api/messaging/unread', (route) =>
    route.fulfill({ json: { conversations: waiting } }),
  )
  await page.reload()
  const menu = page.locator('nav a[href="/messagerie"]').first()
  await expect(menu).toContainText('1')
  release()
  await expect(menu).not.toContainText('1')
})

// Trouvé sur la démo (24/12/2026) : après une coupure, l'écran restait figé sans rien dire.
test('a cut connection or a failed reading never freezes the discussion', async ({ page }) => {
  await open(page, DIRECT)
  await expect(page.getByText('Bonjour', { exact: true }).last()).toBeVisible()
  const found = [message('m-1', 1, 'Bonjour')]
  let failures = 1
  await page.route('**/api/messaging/conversations/*/messages**', (route) => {
    if (failures-- > 0) return route.fulfill({ status: 503, json: {} })
    return route.fulfill({
      json: { messages: found, has_older: false, has_newer: false },
    })
  })
  // La première relecture échoue : la page recommence d'elle-même.
  found.push(message('m-2', 2, 'Arrivé pendant la panne', { author_id: OTHER }))
  await deliver(page, { kind: 'message', conversation: DIRECT, by: OTHER })
  await expect(page.getByText('Arrivé pendant la panne').last()).toBeVisible({ timeout: 8000 })
  // Coupure, puis retour : ce qui est arrivé entre-temps n'est annoncé par personne.
  const reopen = () => page.evaluate(() => (window as unknown as { reopen: () => void }).reopen())
  await reopen()
  found.push(message('m-3', 3, 'Arrivé pendant la coupure', { author_id: OTHER }))
  await reopen()
  await expect(page.getByText('Arrivé pendant la coupure').last()).toBeVisible()
})
