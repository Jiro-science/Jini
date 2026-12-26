// Discussion en bulles, canal simple, bandeau et trombone (SPEC §6.L, ADR-0060), API simulée. Les
// droits sont vérifiés par test_messaging_banners.py et test_messaging_channels.py.
import { expect, test, type Page } from '@playwright/test'

import {
  ACCOUNT,
  DETAIL,
  ME,
  message,
  openActions,
  OTHER,
  OVERVIEW,
  signIn,
  TEAM,
} from './messaging.ts'

const TALK = '00000000-0000-4000-8000-0000000000cc'
const DOCUMENT = '00000000-0000-4000-8000-0000000000dd'
const NOW = new Date()
const ago = (minutes: number) => new Date(NOW.getTime() - minutes * 60_000).toISOString()

const LINE = {
  id: TALK,
  kind: 'channel',
  name: 'Général',
  named: true,
  team_id: TEAM,
  general: true,
  person_id: null as string | null,
  last: null,
  unread: 0,
  mentions: 0,
  marked_unread: false,
  pinned: false,
  private: false,
  closed: false,
  hidden: false,
  notify: 'all',
}
const TEAM_LINE = {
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

const TWO_DAYS = 2 * 24 * 60
const quote = (id: string, author_id: string, excerpt: string) => ({ id, author_id, excerpt })
const MESSAGES = [
  // Ancien sujet, ancienne réponse rangée : le serveur la rend à sa place, avec ce qu'elle citait.
  message('m-1', 1, 'Partagez ici vos idées.', {
    title: "Objectif d'inscriptions",
    at: ago(TWO_DAYS),
    author_id: OTHER,
  }),
  message('m-2', 2, 'Une affiche ?', {
    at: ago(TWO_DAYS - 5),
    reply_to: quote('m-1', OTHER, "Objectif d'inscriptions : Partagez ici vos idées."),
  }),
  message('m-3', 3, "Bonjour, c'est comment ?", { at: ago(60) }),
  message('m-4', 4, "Il faut que ce soit encore un peu plus fluide, l'application Jini", {
    at: ago(59),
  }),
  message('m-5', 5, 'Ça va et toi ? Oui, je regarde ça ce soir', { author_id: OTHER, at: ago(50) }),
  message('m-6', 6, 'Tu as vu la dépense du pôle commercial ?', {
    author_id: OTHER,
    at: ago(49),
    reactions: [{ reaction: 'heart', people: [ME] }],
  }),
  message('m-7', 7, 'Oui, je la valide tout de suite', {
    at: ago(40),
    reply_to: quote('m-6', OTHER, 'Tu as vu la dépense du pôle commercial ?'),
  }),
]
const BANNER = message(
  'm-8',
  8,
  '**Réunion vendredi à 10 h**, salle du 2e. Venez avec vos chiffres.',
  {
    author_id: OTHER,
    at: ago(30),
    banner: true,
    pinned: true,
  },
)

type Options = {
  kind?: 'direct' | 'group' | 'channel'
  detail?: object
  messages?: object[]
  receipts?: object
  readers?: object[]
}
type Sent = { path: string; body: Record<string, unknown> }

async function open(
  page: Page,
  { kind = 'channel', detail = {}, messages, receipts, readers = [] }: Options = {},
) {
  const sent: Sent[] = []
  let shown = { ...DETAIL, ...detail } as typeof DETAIL
  const all = messages ?? MESSAGES
  const line = {
    ...LINE,
    kind,
    name: kind === 'direct' ? 'Marc Ndong' : LINE.name,
    team_id: kind === 'channel' ? TEAM : null,
    person_id: kind === 'direct' ? OTHER : null,
  }
  await signIn(page, { ...OVERVIEW, teams: [TEAM_LINE], conversations: [line] })
  await page.route('**/api/me', (route) =>
    route.fulfill({
      json: { ...ACCOUNT, permissions: [...ACCOUNT.permissions, 'vault.use'] },
    }),
  )
  await page.route('**/api/vault', (route) =>
    route.fulfill({
      json: {
        documents: [
          { id: DOCUMENT, title: 'Statuts de la société', category: 'statutes', readings: [] },
          { id: 'autre', title: 'Bail du dépôt', category: 'contract', readings: [] },
        ],
      },
    }),
  )
  await page.route('**/api/messaging/attachments', (route) =>
    route.fulfill({
      status: 201,
      json: { id: 'f-1', name: 'recu.pdf', kind: 'pdf', size_bytes: 2048, image: false },
    }),
  )
  await page.route('**/api/messaging/messages/**', (route) => {
    const path = new URL(route.request().url()).pathname.split('/messages/')[1] ?? ''
    sent.push({ path, body: (route.request().postDataJSON() ?? {}) as Record<string, unknown> })
    if (path.endsWith('/readers')) return route.fulfill({ json: { readers } })
    if (path.endsWith('banner/remove')) shown = { ...shown, banner: null }
    return route.fulfill({ json: { done: true } })
  })
  await page.route(`**/api/messaging/conversations/${TALK}`, (route) =>
    route.fulfill({ json: shown }),
  )
  await page.route(`**/api/messaging/conversations/${TALK}/**`, (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname.split(`${TALK}/`)[1] ?? ''
    if (path === 'receipts') return route.fulfill({ json: receipts ?? { arrived: 0, read: 0 } })
    if (request.method() === 'GET')
      return route.fulfill({ json: { messages: all, has_older: false, has_newer: false } })
    const body = (request.postDataJSON() ?? {}) as Record<string, unknown>
    sent.push({ path, body })
    if (path !== 'messages' && path !== 'banner') return route.fulfill({ json: { done: true } })
    const created = message(`s-${sent.length}`, 10 + sent.length, String(body.body), {
      at: new Date().toISOString(),
      banner: path === 'banner',
      card: body.card
        ? {
            content: {
              kind: 'document',
              id: DOCUMENT,
              title: 'Statuts de la société',
              detail: 'statutes',
              amount_xaf: null,
            },
          }
        : null,
    })
    if (path === 'banner') shown = { ...shown, banner: created, can_remove_banner: true }
    return route.fulfill({ status: 201, json: created })
  })
  await page.goto(`/messagerie#${TALK}`)
  await expect(page.getByTestId('message').first()).toBeVisible()
  return sent
}

const row = (page: Page, id: string) => page.locator(`#message-${id}`)
const said = (sent: Sent[]) => sent.filter((s) => s.path !== 'read')

async function photo(page: Page, name: string) {
  if (!process.env.JINI_SCREENSHOTS) return
  for (const theme of ['dark', 'light'] as const) {
    await page.emulateMedia({ colorScheme: theme })
    await page.waitForTimeout(400)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/${name}-${test.info().project.name}-${theme}.png`,
    })
  }
}

async function box(page: Page, id: string) {
  const found = await row(page, id).locator('.bubble').boundingBox()
  if (!found) throw new Error(`bulle ${id} introuvable`)
  return found
}

for (const kind of ['direct', 'group', 'channel'] as const)
  test(`mine on the right, the others on the left (${kind})`, async ({ page }) => {
    await open(page, { kind })
    await expect(row(page, 'm-3')).toHaveClass(/\bmien\b/)
    await expect(row(page, 'm-5')).toHaveClass(/\bautre\b/)
    const area = await page.getByRole('log').boundingBox()
    if (!area) throw new Error('discussion introuvable')
    const [mine, other] = [await box(page, 'm-3'), await box(page, 'm-5')]
    expect(area.x + area.width - (mine.x + mine.width)).toBeLessThan(40)
    expect(other.x - area.x).toBeLessThan(40)
    expect(mine.x).toBeGreaterThan(other.x)
    // Une bulle ne prend jamais toute la largeur.
    for (const id of ['m-4', 'm-5', 'm-7'])
      expect((await box(page, id)).width).toBeLessThanOrEqual(
        Math.min(640, area.width * (test.info().project.use.isMobile ? 0.84 : 0.65)) + 1,
      )

    // Série : collée, et le nom sur la première bulle des autres seulement.
    const [first, next] = [await box(page, 'm-5'), await box(page, 'm-6')]
    expect(next.y - (first.y + first.height)).toBeCloseTo(3, 0)
    const names = page.locator('.message-author')
    await expect(names).toHaveCount(kind === 'direct' ? 0 : 2)
    if (kind !== 'direct') {
      await expect(row(page, 'm-5').locator('.message-author')).toHaveText('Marc Ndong')
      await expect(row(page, 'm-6').locator('.message-author')).toHaveCount(0)
    }
    await photo(page, `bulles-${kind}`)
  })

test('an old topic and an old reply show in the plain discussion', async ({ page }) => {
  await open(page)
  await expect(page.getByTestId('message')).toHaveCount(MESSAGES.length)
  await expect(row(page, 'm-1').getByTestId('message-title')).toHaveText("Objectif d'inscriptions")
  await expect(row(page, 'm-2').locator('.message-reply')).toContainText('Partagez ici vos idées.')
  await expect(page.getByTestId('message-field')).toHaveCount(1)
  await expect(page.getByTestId('message-field')).toHaveAttribute(
    'data-placeholder',
    'Écrire dans Général',
  )
})

test('touching a quote shows the message it quotes', async ({ page }) => {
  await open(page, { kind: 'direct' })
  await row(page, 'm-2').locator('.message-reply').click()
  await expect(row(page, 'm-1')).toHaveClass(/highlighted/)
  await expect(row(page, 'm-1')).toBeInViewport()
})

for (const kind of ['channel', 'group', 'direct'] as const)
  test(`ticks in a ${kind}: sent, arrived, read by all`, async ({ page }) => {
    await open(page, { kind, receipts: { arrived: 4, read: 3 } })
    const tick = (id: string) => row(page, id).getByTestId('message-seen')
    await expect(tick('m-3')).toHaveAttribute('data-tick', 'read')
    await expect(tick('m-4')).toHaveAttribute('data-tick', 'arrived')
    await expect(tick('m-7')).toHaveAttribute('data-tick', 'sent')
    await expect(tick('m-5')).toHaveCount(0)
    const colour = (id: string) => tick(id).evaluate((e) => getComputedStyle(e).color)
    expect(await colour('m-3')).not.toBe(await colour('m-4'))
    expect(await colour('m-4')).toBe(await colour('m-7'))
  })

test('the menu of my message in a channel says who has read it, and when', async ({ page }) => {
  await open(page, { readers: [{ person_id: OTHER, read_at: ago(3) }] })
  await openActions(row(page, 'm-7'))
  await page.getByTestId('message-readers').click()
  await expect(page.getByTestId('reader')).toHaveCount(1)
  await expect(page.getByTestId('reader')).toContainText('Marc')
  await expect(page.getByTestId('reader').locator('time')).toHaveAttribute('datetime', ago(3))
})

test('answering quotes the message, and can be cancelled', async ({ page, isMobile }) => {
  const sent = await open(page)
  const target = row(page, 'm-6')
  if (isMobile) {
    // Un doigt qui fait défiler n'ouvre rien ; un appui long, si.
    const at = { pointerType: 'touch', isPrimary: true, bubbles: true, clientX: 100, clientY: 100 }
    await target.dispatchEvent('pointerdown', at)
    await target.dispatchEvent('pointermove', { ...at, clientY: 160 })
    await page.waitForTimeout(700)
    await expect(page.getByTestId('message-actions')).toHaveCount(0)
    await openActions(target)
    await page.getByTestId('message-reply').click()
  } else {
    await target.hover()
    await photo(page, 'survol')
    await target.getByTestId('quick-like').click()
    await expect
      .poll(() => sent.map((s) => s.body))
      .toContainEqual({ reaction: 'like', active: true })
    await target.hover()
    await target.getByTestId('message-answer').click()
  }
  const context = page.locator('.composer-context')
  await expect(context).toContainText('Tu as vu la dépense')
  await expect(page.getByTestId('message-field')).toBeFocused()
  await photo(page, 'repondre')
  await page.getByTestId('composer-cancel').click()
  await expect(context).toHaveCount(0)

  await openActions(target)
  await page.getByTestId('message-reply').click()
  await page.keyboard.type('Merci Marc')
  await page.getByTestId('message-send').click()
  await expect
    .poll(() => said(sent).at(-1)?.body)
    .toEqual({ body: 'Merci Marc', reply_to: 'm-6', attachments: [], priority: 'normal' })
})

test('a right click opens the actions, but not on a link', async ({ page, isMobile }) => {
  test.skip(isMobile)
  await open(page, {
    messages: [message('m-1', 1, 'Voir https://exemple.ga ou ici', { author_id: OTHER })],
  })
  // Le menu du navigateur, qu'un test ne referme pas, reste au lien : on n'envoie que l'événement.
  const kept = await row(page, 'm-1')
    .locator('.message-text a')
    .evaluate((link) =>
      link.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true })),
    )
  expect(kept).toBe(true)
  await expect(page.getByTestId('message-actions')).toHaveCount(0)
  await row(page, 'm-1')
    .locator('.message-text')
    .click({ button: 'right', position: { x: 6, y: 8 } })
  await expect(page.getByTestId('message-actions')).toBeVisible()
})

test('the banner stays on top, opens in full and is removed', async ({ page }) => {
  const sent = await open(page, {
    messages: [...MESSAGES, BANNER],
    detail: { banner: BANNER, can_remove_banner: true },
  })
  await expect(row(page, 'm-8')).toHaveClass(/bandeau/)
  await expect(row(page, 'm-8')).toContainText('Bandeau de Marc Ndong')
  const line = page.getByTestId('banner-line')
  await expect(line).toContainText('Réunion vendredi à 10 h, salle du 2e')
  await photo(page, 'bandeau')
  await line.click()
  await expect(page.getByTestId('banner')).toContainText('Venez avec vos chiffres.')
  await photo(page, 'bandeau-entier')
  await page.getByTestId('banner-remove').click()
  await expect(line).toHaveCount(0)
  await expect(page.getByTestId('banner')).toHaveCount(0)
  expect(said(sent).map((s) => s.path)).toEqual(['m-8/banner/remove'])
  // Il reste dans la discussion.
  await expect(row(page, 'm-8')).toHaveClass(/bandeau/)
})

test('a member sees the banner without being able to remove it', async ({ page }) => {
  await open(page, { messages: [...MESSAGES, BANNER], detail: { banner: BANNER } })
  await page.getByTestId('banner-line').click()
  await expect(page.getByTestId('banner-jump')).toBeVisible()
  await expect(page.getByTestId('banner-remove')).toHaveCount(0)
})

test('the paper clip offers each choice, and the banner to those who may', async ({
  page,
  isMobile,
}) => {
  const sent = await open(page, { detail: { can_banner: true } })
  const clip = page.getByTestId('attach')
  const expected = ['camera', 'photos', 'document', 'vault', 'poll', 'banner']
  await expect(page.getByTestId('open-camera')).toHaveCount(isMobile ? 1 : 0)
  await clip.click()
  await photo(page, 'trombone')
  for (const key of expected)
    await expect(page.getByTestId(`attach-${key}`)).toHaveCount(
      key === 'camera' && !isMobile ? 0 : 1,
    )
  await expect(page.getByTestId('files-camera')).toHaveAttribute('capture', 'environment')

  await page.getByTestId('attach-banner').click()
  await page.getByLabel('Information').fill('Bureau fermé lundi')
  await photo(page, 'bandeau-nouveau')
  await page.getByTestId('banner-publish').click()
  await expect(page.getByTestId('banner-line')).toContainText('Bureau fermé lundi')
  expect(said(sent)).toEqual([{ path: 'banner', body: { body: 'Bureau fermé lundi' } }])

  await clip.click()
  await page.getByTestId('attach-poll').click()
  await expect(page.getByTestId('new-poll')).toBeVisible()
})

test('someone who does not own the channel has no banner to publish', async ({ page }) => {
  await open(page)
  await page.getByTestId('attach').click()
  await expect(page.getByTestId('attach-poll')).toBeVisible()
  await expect(page.getByTestId('attach-banner')).toHaveCount(0)
})

test('a file chosen, then one dropped anywhere, joins the message', async ({ page }) => {
  await open(page)
  const file = { name: 'recu.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4') }
  for (const key of ['document', 'photos']) {
    await page.getByTestId('attach').click()
    const picking = page.waitForEvent('filechooser')
    await page.getByTestId(`attach-${key}`).click()
    const chooser = await picking
    if (key === 'document') await chooser.setFiles(file)
  }
  await expect(page.getByTestId('pending-file')).toHaveCount(1)
  await page.evaluate(() => {
    const transfer = new DataTransfer()
    transfer.items.add(new File(['%PDF-1.4'], 'autre.pdf', { type: 'application/pdf' }))
    for (const type of ['dragover', 'drop']) {
      const event = new DragEvent(type, { bubbles: true, cancelable: true })
      Object.defineProperty(event, 'dataTransfer', { value: transfer })
      document.querySelector('[role=log]')?.dispatchEvent(event)
    }
  })
  await expect(page.getByTestId('pending-file')).toHaveCount(2)
  await expect(page.locator('.thread')).not.toHaveAttribute('data-drop')
})

test('a document of the vault leaves as a link', async ({ page }) => {
  const sent = await open(page)
  await page.getByTestId('attach').click()
  await page.getByTestId('attach-vault').click()
  await expect(page.getByTestId('vault-option')).toHaveCount(2)
  await page.getByTestId('vault-search').fill('statuts')
  await expect(page.getByTestId('vault-option')).toHaveCount(1)
  await page.getByTestId('vault-send').click()
  await expect(page.getByTestId('form-missing')).toBeVisible()
  await page.getByTestId('vault-option').click()
  await photo(page, 'depuis-jini')
  await page.getByTestId('vault-send').click()
  await expect(page.getByTestId('card')).toHaveAttribute('href', `/coffre-fort#${DOCUMENT}`)
  expect(said(sent).at(-1)?.body).toEqual({ body: '', card: { kind: 'document', id: DOCUMENT } })
})

test('a reserved document shows nothing of itself', async ({ page }) => {
  await open(page, { messages: [message('m-1', 1, '', { card: { content: null } })] })
  await expect(page.getByTestId('card-closed')).toBeVisible()
  await expect(page.getByTestId('card')).toHaveCount(0)
})

test('a closed channel stays as it is', async ({ page }) => {
  await open(page, {
    detail: { can_write: false, can_delete: false, why_not: 'Ce canal est fermé' },
    messages: [message('m-1', 1, 'À moi')],
  })
  await openActions(page.getByTestId('message'))
  await expect(page.getByTestId('message-save')).toBeVisible()
  await expect(page.getByTestId('message-edit')).toHaveCount(0)
  await expect(page.getByTestId('message-delete')).toHaveCount(0)
  await page.keyboard.press('Escape')
  await expect(page.getByTestId('thread-closed')).toBeVisible()
  await expect(page.getByTestId('message-field')).toHaveCount(0)
})

for (const width of [360, 1024, 1280, 1440])
  test(`nothing overflows at ${width} px`, async ({ page, isMobile }) => {
    test.skip(isMobile ? width > 360 : width === 360)
    await page.setViewportSize({ width, height: isMobile ? 640 : 800 })
    const long = 'x'.repeat(300)
    await open(page, {
      messages: [
        ...MESSAGES,
        message('l-1', 20, long, { at: ago(2) }),
        message('l-2', 21, long, { author_id: OTHER, at: ago(1), edited: true, saved: true }),
        BANNER,
      ],
      detail: { banner: BANNER, can_banner: true },
    })
    await page.getByTestId('message-field').click()
    await page.keyboard.type('Bonjour')
    await photo(page, `largeur-${width}`)
    const wide = await page
      .locator('.thread, .thread-messages, .bubble, .composer, .composer-row')
      .evaluateAll((all) =>
        all.filter((e) => e.scrollWidth > e.clientWidth + 1).map((e) => e.className),
      )
    expect(wide).toEqual([])
  })

test('the menu looks the same from the messaging as from the home page', async ({
  page,
  isMobile,
}) => {
  test.skip(!isMobile)
  const look = async () => {
    await page.getByTestId('menu-toggle').click()
    const links = page.locator('.sidebar nav:visible a')
    await expect(links.first()).toBeVisible()
    return links.evaluateAll((all) =>
      all.map((a) => {
        const { display, flexDirection, textDecorationLine } = getComputedStyle(a)
        const { x, width, height } = a.getBoundingClientRect()
        return { text: a.textContent, display, flexDirection, textDecorationLine, x, width, height }
      }),
    )
  }
  await signIn(page, OVERVIEW)
  await page.goto('/')
  const home = await look()
  await page.goto('/messagerie')
  const here = await look()
  await photo(page, 'menu')
  expect(here).toEqual(home)
  expect(new Set(here.map((a) => a.textDecorationLine))).toEqual(new Set(['none']))
})

test('a slow conversation says that it is loading', async ({ page }) => {
  await open(page)
  await page.route(/\/conversations\/[^/]+\/messages/, async (route) => {
    await new Promise((done) => setTimeout(done, 1500))
    await route.fallback()
  })
  await page.reload()
  const wait = page.getByTestId('thread').getByRole('status', { name: 'Chargement' })
  await expect(wait).toBeVisible()
  await expect(page.getByTestId('message').first()).toBeVisible()
  await expect(wait).toHaveCount(0)
})

for (const scheme of ['light', 'dark'] as const)
  test(`an unread conversation never looks like a loading page (${scheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme, reducedMotion: 'reduce' })
    const last = {
      at: ago(5),
      author_id: OTHER,
      excerpt: 'Bonjour Awa',
      has_files: false,
      has_card: false,
    }
    const direct = {
      ...LINE,
      kind: 'direct',
      name: 'Marc Ndong',
      team_id: null,
      general: false,
      last,
    }
    await signIn(page, {
      ...OVERVIEW,
      conversations: [
        { ...direct, person_id: OTHER, unread: 3 },
        { ...direct, id: DOCUMENT, kind: 'group', name: 'Lu', unread: 0 },
      ],
    })
    await page.goto('/messagerie')
    const unread = page.getByTestId('conversation').filter({ hasText: '3 non lus' })
    await expect(unread).toBeVisible()
    const read = page.getByTestId('conversation').filter({ hasText: 'Lu' }).last()
    const look = (row: typeof unread) =>
      row.locator('.conversation-main, .conversation-main *').evaluateAll((parts) =>
        parts.map((part) => {
          const style = getComputedStyle(part)
          return [style.backgroundColor, style.opacity, style.animationName]
        }),
      )
    for (const part of await look(unread)) expect(part).toEqual(['rgba(0, 0, 0, 0)', '1', 'none'])
    const count = await unread.locator('.count').boundingBox()
    expect(count?.width).toBeLessThan(40)
    expect(count?.height).toBeLessThan(30)
    // Une conversation non lue tient la même place qu'une conversation lue.
    const [tall, usual] = [await unread.boundingBox(), await read.boundingBox()]
    expect(Math.abs((tall?.height ?? 0) - (usual?.height ?? 99))).toBeLessThan(4)
  })

test('the messaging bar signs out', async ({ page, isMobile }) => {
  test.skip(isMobile, 'Au téléphone, le menu du compte déconnecte.')
  await signIn(page, OVERVIEW)
  await page.route('**/api/auth/session', (route) => route.fulfill({ json: { csrf_token: 'x' } }))
  let left = 0
  await page.route('**/api/auth/logout', (route) => {
    left += 1
    return left === 1
      ? route.fulfill({ status: 500, json: {} })
      : route.fulfill({ json: { logout_url: '/files' } })
  })
  await page.goto('/messagerie')
  const leave = page.getByTestId('rail-leave')
  await expect(leave).toHaveText('Se déconnecter')
  // Le nom tient dans la barre étroite, sans le cadre des boutons ordinaires.
  expect(await leave.evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThanOrEqual(0)
  await expect(leave).toHaveCSS('border-top-width', '0px')
  await leave.click()
  await expect(leave).toHaveText('Réessayer')
  await leave.click()
  await expect(page).toHaveURL(/\/files$/)
})
