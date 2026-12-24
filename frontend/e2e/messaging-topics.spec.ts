// Canal mixte (SPEC §6.L, étape F5), API simulée : discussion, sujets avec titre, réponses dépliées
// sur place, lignes de rappel et bandeau. Les droits sont vérifiés par test_messaging_topics.py.
import { expect, test, type Page } from '@playwright/test'

import { ME, message, OTHER, OVERVIEW, signIn, TEAM } from './messaging.ts'

const CHANNEL = '00000000-0000-4000-8000-0000000000cc'
const LINE = {
  id: CHANNEL,
  kind: 'channel',
  name: 'Général',
  named: true,
  team_id: TEAM,
  general: true,
  person_id: null,
  last: null,
  unread: 0,
  mentions: 0,
  threads_unread: 1,
  marked_unread: false,
  pinned: false,
  private: false,
  closed: false,
  hidden: false,
  notify: 'mentions',
}
const NOW = new Date()
const ago = (minutes: number) => new Date(NOW.getTime() - minutes * 60_000).toISOString()
const DAY = 24 * 60

const TOPIC = message('m-1', 1, 'Partagez ici vos idées.', {
  title: "Objectif d'inscriptions",
  at: ago(2 * DAY),
  priority: 'important',
  thread: { replies: 2, unread: 1, last_at: ago(1), people: [OTHER, ME] },
})
const PLAIN = message('m-2', 2, 'Je passe au dépôt.', { author_id: OTHER, at: ago(2 * DAY - 1) })
const LONG = message('m-3', 3, `Le véhicule ${'très '.repeat(30)}lent.`, { at: ago(2 * DAY - 2) })
const REPLIES = [
  message('r-1', 4, 'Une affiche ?', { thread_id: 'm-1', at: ago(DAY) }),
  message('r-2', 5, '**Des flyers** aux péages ?', {
    author_id: OTHER,
    thread_id: 'm-1',
    at: ago(1),
  }),
]
const notice = (more: object = {}) => ({
  key: 'm-1:1',
  message_id: 'r-2',
  seq: 5,
  at: ago(1),
  author_id: OTHER,
  excerpt: 'Des flyers aux péages ?',
  replies: 1,
  thread_id: 'm-1',
  title: "Objectif d'inscriptions",
  about: 'Partagez ici vos idées.',
  ...more,
})
const topic = (message_id: string, title: string, unread = 0) => ({
  message_id,
  title,
  author_id: ME,
  at: ago(2 * DAY),
  last_at: ago(1),
  replies: 2,
  unread,
})

type Options = { notices?: object[]; can_write?: boolean; topics?: object[]; kind?: string }

async function open(page: Page, options: Options = {}) {
  const sent: { path: string; body: Record<string, unknown> }[] = []
  const team = {
    id: TEAM,
    kind: 'shared',
    name: 'Lancement Libreville',
    color: 'amber',
    logo: null,
    closed: false,
    can_add_channel: false,
    owner: false,
    can_manage: false,
    can_leave: true,
    members_create: true,
    members_call: true,
    members: [ME, OTHER],
    owners: [OTHER],
    rule: null,
    by_rule: [],
    can_change_rule: false,
    can_exclude: false,
    excludable: [],
  }
  const line = { ...LINE, kind: options.kind ?? 'channel' }
  await signIn(page, { ...OVERVIEW, teams: [team], conversations: [line] })
  await page.route(`**/api/messaging/conversations/${CHANNEL}`, (route) =>
    route.fulfill({
      json: {
        participants: [ME, OTHER],
        can_write: options.can_write ?? true,
        why_not: 'Ce canal est fermé',
        can_change: false,
        can_pin: false,
        can_close: false,
        owners: [],
        calls: [],
        pinned: [],
        threads: [TOPIC],
        topics: options.topics ?? [
          topic('m-1', "Objectif d'inscriptions", 1),
          topic('m-9', 'Congés'),
        ],
        department_id: null,
        tabs: [],
        read_until: [],
        shared: null,
      },
    }),
  )
  await page.route(`**/api/messaging/messages/*/reaction`, (route) => {
    sent.push({ path: 'reaction', body: route.request().postDataJSON() as Record<string, unknown> })
    return route.fulfill({ json: { done: true } })
  })
  await page.route(`**/api/messaging/conversations/${CHANNEL}/**`, (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname.split(`${CHANNEL}/`)[1] ?? ''
    if (path === 'topics')
      return route.fulfill({
        json: {
          topics: [topic('m-1', "Objectif d'inscriptions", 1), topic('m-9', 'Congés de février')],
          complete: true,
        },
      })
    if (request.method() === 'GET')
      return route.fulfill({
        json: url.searchParams.has('thread')
          ? {
              messages: [TOPIC, ...REPLIES],
              replies: [],
              notices: [],
              has_older: false,
              has_newer: false,
            }
          : {
              messages: [TOPIC, PLAIN, LONG],
              replies: REPLIES,
              notices: options.notices ?? [notice()],
              has_older: false,
              has_newer: false,
            },
      })
    const body = (request.postDataJSON() ?? {}) as Record<string, unknown>
    sent.push({ path, body })
    if (path !== 'messages') return route.fulfill({ json: { done: true } })
    return route.fulfill({
      status: 201,
      json: message(`s-${sent.length}`, 10 + sent.length, String(body.body), {
        title: body.title || null,
        thread_id: body.thread_id,
        at: new Date().toISOString(),
      }),
    })
  })
  await page.goto(`/messagerie#${CHANNEL}`)
  await expect(page.getByTestId('message').first()).toBeVisible()
  return sent
}

const post = (page: Page, text: string) => page.getByTestId('post').filter({ hasText: text })
const said = (sent: { path: string; body: Record<string, unknown> }[]) =>
  sent.filter((s) => s.path === 'messages').map((s) => s.body)

async function photo(page: Page, name: string) {
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/${name}-${test.info().project.name}.png`,
    })
}

test('a channel reads like a discussion, with its topics as cards', async ({ page }) => {
  const sent = await open(page)
  // Une seule zone d'écriture : aucune case de réponse ouverte.
  await expect(page.getByTestId('message-field')).toHaveCount(1)
  const card = post(page, "Objectif d'inscriptions")
  await expect(card.getByRole('heading', { name: "Objectif d'inscriptions" })).toBeVisible()
  const preview = card.getByTestId('replies-toggle')
  await expect(preview).toContainText('2 réponses')
  await expect(preview.getByTestId('replies-new')).toHaveText('1 nouvelle')
  await expect(preview).toContainText('Marc : Des flyers aux péages ?')
  await expect(post(page, 'Je passe au dépôt.').getByTestId('replies-toggle')).toHaveCount(0)
  // La réponse d'aujourd'hui se signale sous « Aujourd'hui », même sans autre message ce jour-là.
  await expect(page.locator('.thread-day').last()).toHaveText(/Aujourd'hui|Hier/)
  await photo(page, 'canal')
  expect(sent.filter((s) => s.path === 'read' && s.body.thread_id)).toEqual([])

  // Dépliées sur place, lues, puis repliées.
  await preview.click()
  await expect(card.getByTestId('replies')).toContainText('Une affiche ?')
  await expect(card.getByTestId('message-field')).toHaveAttribute(
    'data-placeholder',
    'Répondre à Awa',
  )
  await expect(card.getByTestId('message-field')).not.toBeFocused()
  await expect
    .poll(() => sent.filter((s) => s.path === 'read').map((s) => s.body))
    .toContainEqual({ seq: 5, thread_id: 'm-1' })
  await photo(page, 'canal-deplie')
  await card.getByTestId('replies-toggle').click()
  await expect(card.getByTestId('replies')).toHaveCount(0)
})

test('the reminder line leads to the reply', async ({ page }) => {
  await open(page)
  const line = page.getByTestId('reply-notice')
  await expect(line).toContainText("Marc a répondu dans Objectif d'inscriptions : Des flyers")
  await line.click()
  await expect(page.locator('#message-r-2')).toHaveClass(/highlighted/)
  await expect(page.locator('#message-r-2')).toBeInViewport()
})

test('reminder lines are grouped, and name a message without title', async ({ page }) => {
  await open(page, {
    notices: [
      notice({ replies: 3 }),
      notice({ key: 'm-2:1', seq: 6, title: null, about: 'Je passe au dépôt.', thread_id: 'm-2' }),
      notice({ key: 'm-3:1', seq: 7, title: null, about: null, thread_id: 'm-3' }),
    ],
  })
  const lines = page.getByTestId('reply-notice')
  await expect(lines.nth(0)).toContainText("3 nouvelles réponses dans Objectif d'inscriptions")
  await expect(lines.nth(1)).toContainText('Marc a répondu à « Je passe au dépôt. »')
  await expect(lines.nth(2)).toContainText('Marc a répondu à un message supprimé')
})

test('without its last reply, a reminder line goes back to the one before', async ({ page }) => {
  await open(page, {
    notices: [notice({ replies: 2, message_id: 'r-1', author_id: ME, seq: 5 })],
  })
  await expect(page.getByTestId('reply-notice')).toContainText('2 nouvelles réponses')
  // Le serveur ne rend que les lignes placées après le repère demandé.
  await page.route(`**/api/messaging/conversations/${CHANNEL}/messages?*after=*`, (route) => {
    const after = Number(new URL(route.request().url()).searchParams.get('after'))
    return route.fulfill({
      json: {
        messages: [],
        replies: [],
        notices: after < 4 ? [notice({ message_id: 'r-0', seq: 4, excerpt: 'Avant' })] : [],
        has_older: true,
        has_newer: false,
      },
    })
  })
  await page.route('**/api/messaging/messages/r-1/delete', (route) =>
    route.fulfill({ json: { done: true } }),
  )
  await page.getByTestId('replies-toggle').click()
  const mine = page.locator('#message-r-1')
  await mine.hover()
  await mine.getByTestId('message-more').click()
  await page.getByTestId('message-delete').click()
  await page.getByTestId('message-delete-confirm').click()
  await expect(page.getByTestId('reply-notice')).toHaveText(/Marc a répondu dans .* : Avant/)
})

test('a topic is published with its title', async ({ page }) => {
  const sent = await open(page)
  const send = page.getByTestId('message-send')
  await page.getByTestId('message-field').click()
  await page.keyboard.type('Ouverture le 15.')
  await expect(send).toHaveText('Envoyer')
  await page.getByTestId('add-title').click()
  const title = page.getByTestId('topic-title')
  await expect(title).toBeFocused()
  await expect(send).toHaveText('Publier')
  await expect(send).toBeDisabled()
  await page.keyboard.type("Ouverture du dépôt d'Owendo")
  await expect(send).toBeEnabled()
  // « Entrée » passe au texte, sans publier.
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('message-field')).toBeFocused()
  // La zone d'écriture a grandi : la dernière ligne reste visible.
  await expect(page.getByTestId('reply-notice')).toBeInViewport({ ratio: 1 })
  await photo(page, 'sujet-ecrire')
  // Un sujet ne se prévoit pas pour plus tard.
  await page.getByTestId('message-plus').click()
  await expect(page.getByTestId('message-plus-later')).toHaveAttribute('aria-disabled', 'true')
  await page.keyboard.press('Escape')
  await send.click()
  await expect
    .poll(() => said(sent))
    .toEqual([
      {
        body: 'Ouverture le 15.',
        title: "Ouverture du dépôt d'Owendo",
        reply_to: null,
        attachments: [],
        priority: 'normal',
        thread_id: null,
      },
    ])
  await expect(page.getByRole('heading', { name: "Ouverture du dépôt d'Owendo" })).toBeVisible()
  await expect(title).toHaveCount(0)

  // Titre retiré : un message simple.
  await page.getByTestId('add-title').click()
  await page.keyboard.type('Finalement')
  await page.getByTestId('add-title').click()
  await expect(page.getByTestId('message-field')).toBeFocused()
  await page.keyboard.type('Merci')
  await send.click()
  await expect.poll(() => said(sent).at(-1)).toMatchObject({ body: 'Merci', title: '' })
})

test('answering opens one box, under that message', async ({ page, isMobile }) => {
  const sent = await open(page)
  const plain = post(page, 'Je passe au dépôt.')
  if (isMobile) {
    // Un appui long ouvre les actions ; un doigt qui glisse, non.
    const target = plain.getByTestId('message')
    const at = { pointerType: 'touch', isPrimary: true, bubbles: true, clientX: 100, clientY: 100 }
    await target.dispatchEvent('pointerdown', at)
    await target.dispatchEvent('pointermove', { ...at, clientY: 160 })
    await page.waitForTimeout(700)
    await expect(page.getByTestId('message-actions')).toHaveCount(0)
    await target.dispatchEvent('pointerdown', at)
    await expect(page.getByTestId('message-actions')).toBeVisible()
    await page.getByTestId('message-reply').click()
  } else {
    await plain.getByTestId('message').hover()
    await photo(page, 'canal-survol')
    await plain.getByTestId('quick-like').click()
    await expect
      .poll(() => sent.map((s) => s.body))
      .toContainEqual({ reaction: 'like', active: true })
    await plain.getByTestId('message').hover()
    await plain.getByTestId('message-answer').click()
  }
  await expect(page.getByTestId('message-field')).toHaveCount(2)
  await expect(plain.getByTestId('message-field')).toBeFocused()
  await expect(plain.getByTestId('add-title')).toHaveCount(0)
  await page.keyboard.type('Merci Marc')
  await photo(page, 'canal-repondre')
  await plain.getByTestId('message-send').click()
  await expect
    .poll(() => said(sent))
    .toEqual([expect.objectContaining({ body: 'Merci Marc', thread_id: 'm-2', title: '' })])
  await expect(plain.getByTestId('replies')).toContainText('Merci Marc')
})

test('the band and the full list lead to a topic', async ({ page }) => {
  await open(page)
  const chips = page.getByTestId('topic-chip')
  await expect(chips).toHaveCount(2)
  await expect(chips.first()).toHaveAccessibleName(/Objectif d'inscriptions 1 réponse non lue/)
  await page.getByTestId('all-topics').click()
  await expect(page.getByTestId('topic-line')).toHaveCount(2)
  await page.getByTestId('topic-search').fill('conges')
  await expect(page.getByTestId('topic-line')).toHaveText(/Congés de février/)
  await page.getByTestId('topic-search').fill('objectif')
  await photo(page, 'sujets')
  await page.getByTestId('topic-line').click()
  await expect(page.getByTestId('topics')).toHaveCount(0)
  await expect(page.locator('#message-m-1')).toHaveClass(/highlighted/)
  await expect(post(page, "Objectif d'inscriptions").getByTestId('replies')).toBeVisible()
})

test('a closed channel still unfolds, without a box', async ({ page }) => {
  await open(page, { can_write: false })
  await page.getByTestId('replies-toggle').click()
  await expect(page.getByTestId('replies')).toContainText('Une affiche ?')
  await expect(page.getByTestId('message-field')).toHaveCount(0)
})

test('groups keep their presentation', async ({ page }) => {
  await open(page, { kind: 'group', notices: [], topics: [] })
  await expect(page.getByTestId('message-field')).toBeVisible()
  for (const absent of ['add-title', 'topic-band', 'post', 'replies-toggle', 'quick-like'])
    await expect(page.getByTestId(absent)).toHaveCount(0)
})

test('nothing overflows on a small phone', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 640 })
  await open(page)
  await page.getByTestId('replies-toggle').click()
  await page.getByTestId('add-title').last().click()
  await photo(page, 'canal-360')
  const wide = await page
    .locator('.thread, .composer-tools, .replies, .topic-band')
    .evaluateAll((all) =>
      all.filter((e) => e.scrollWidth > e.clientWidth + 1).map((e) => e.className),
    )
  expect(wide).toEqual([])
})
