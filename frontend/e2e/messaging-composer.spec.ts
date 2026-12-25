// Zone d'écriture et sondages (SPEC §6.L, étape F4), API simulée : ce que la personne voit pendant
// qu'elle écrit, et le texte exact qui part. Les droits sont vérifiés par test_messaging_*.py.
import { expect, test, type Locator, type Page } from '@playwright/test'

import { DETAIL, ME, message, openActions, OTHER, OVERVIEW, signIn } from './messaging.ts'

const TALK = '00000000-0000-4000-8000-0000000000aa'
const POLL = '00000000-0000-4000-8000-0000000000bb'
const GROUP = {
  id: TALK,
  kind: 'group',
  name: 'Dépôt',
  named: true,
  team_id: null,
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
}

const poll = (first: string[], second: string[], closed_at: string | null = null) => ({
  options: [
    { id: 'jeudi', label: 'Jeudi midi', people: first },
    { id: 'vendredi', label: 'Vendredi midi', people: second },
  ],
  readers: 9,
  closed_at,
})

type Sent = { path: string; body: Record<string, unknown> }

async function open(page: Page, first: object = message('m-1', 1, 'Bonjour')) {
  const sent: Sent[] = []
  await signIn(page, { ...OVERVIEW, conversations: [GROUP] })
  await page.route(`**/api/messaging/conversations/${TALK}`, (route) =>
    route.fulfill({ json: DETAIL }),
  )
  await page.route(`**/api/messaging/conversations/${TALK}/**`, (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname.split(`${TALK}/`)[1] ?? ''
    if (request.method() === 'GET')
      return route.fulfill({
        json: { messages: [first], has_older: false, has_newer: false },
      })
    const body = (request.postDataJSON() ?? {}) as Record<string, unknown>
    if (path === 'messages') {
      sent.push({ path, body })
      return route.fulfill({
        status: 201,
        json: message(`m-${sent.length + 1}`, sent.length + 1, String(body.body), {
          priority: body.priority,
          at: new Date().toISOString(),
        }),
      })
    }
    return route.fulfill({ json: { done: true } })
  })
  await page.goto(`/messagerie#${TALK}`)
  await expect(page.getByTestId('message-field')).toBeVisible()
  return sent
}

const field = (page: Page) => page.getByTestId('message-field')
const bodyOf = (sent: Sent[]) => sent.at(-1)?.body.body

async function send(page: Page, sent: Sent[]) {
  const before = sent.length
  await page.getByTestId('message-send').click()
  await expect.poll(() => sent.length).toBe(before + 1)
  await expect(field(page)).toHaveText('')
}

/** Colle comme un autre site le ferait : du HTML et du texte. */
async function paste(target: Locator, html: string, text: string) {
  await target.evaluate(
    (element, data) => {
      const transfer = new DataTransfer()
      transfer.setData('text/html', data.html)
      transfer.setData('text/plain', data.text)
      const event = new ClipboardEvent('paste', { bubbles: true, cancelable: true })
      // Firefox remplace par un presse-papiers vide celui qu'on donne au constructeur.
      Object.defineProperty(event, 'clipboardData', { value: transfer })
      element.dispatchEvent(event)
    },
    { html, text },
  )
}

async function photo(page: Page, name: string) {
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/${name}-${test.info().project.name}.png`,
    })
}

test('formatting shows as you write, and leaves as the same markup', async ({ page }) => {
  const sent = await open(page)
  await expect(page.getByTestId('format-bold')).toHaveCount(0)
  await field(page).click()
  await page.getByTestId('open-format').click()
  // Cliquer puis écrire.
  await page.getByTestId('format-bold').click()
  await expect(page.getByTestId('format-bold')).toHaveAttribute('aria-pressed', 'true')
  await page.keyboard.type('Rappel :')
  await page.getByTestId('format-bold').click()
  await page.keyboard.type(' contrôle ')
  await page.keyboard.press('ControlOrMeta+i')
  await page.keyboard.type('vendredi')
  await page.keyboard.press('ControlOrMeta+i')
  await page.keyboard.press('Shift+Enter')
  await page.getByTestId('format-list').click()
  await page.keyboard.type('gilets')
  await page.keyboard.press('Shift+Enter')
  await page.keyboard.type('papiers')
  await expect(field(page).locator('b')).toHaveText('Rappel :')
  await expect(field(page).locator('i')).toHaveText('vendredi')
  await expect(field(page).locator('li')).toHaveText(['gilets', 'papiers'])
  await expect(field(page)).not.toContainText('*')
  await photo(page, 'mise-en-forme')
  // Une puce vide termine la liste, puis une citation.
  await page.keyboard.press('Shift+Enter')
  await page.keyboard.press('Shift+Enter')
  await page.getByTestId('format-quote').click()
  await page.keyboard.type('Vu au dépôt')
  await expect(field(page).locator('blockquote')).toHaveText('Vu au dépôt')
  await page.keyboard.press('Shift+Enter')
  await page.keyboard.press('Shift+Enter')
  await page.keyboard.type('Merci')
  await send(page, sent)
  expect(bodyOf(sent)).toBe(
    '**Rappel :** contrôle *vendredi*\n- gilets\n- papiers\n> Vu au dépôt\nMerci',
  )
  const shown = page.getByTestId('message').last()
  await expect(shown.locator('strong', { hasText: 'Rappel' })).toBeVisible()
  await expect(shown.locator('em')).toHaveText('vendredi')
  await expect(shown.locator('li li, .message-text li')).toHaveText(['gilets', 'papiers'])
  await expect(shown.locator('blockquote')).toHaveText('Vu au dépôt')
  await expect(shown.locator('.message-text')).not.toContainText('*')
})

test('selected words take and lose a format, together too', async ({ page }) => {
  const sent = await open(page)
  await field(page).click()
  await page.keyboard.type('urgent')
  await page.keyboard.press('ControlOrMeta+a')
  await page.keyboard.press('ControlOrMeta+b')
  await page.keyboard.press('ControlOrMeta+i')
  await send(page, sent)
  expect(bodyOf(sent)).toBe('***urgent***')
  await expect(page.getByTestId('message').last().locator('strong em')).toHaveText('urgent')

  await page.getByTestId('open-format').click()
  await page.keyboard.type('calme')
  await page.keyboard.press('ControlOrMeta+a')
  await page.getByTestId('format-bold').click()
  await page.getByTestId('format-bold').click()
  await page.getByTestId('format-quote').click()
  await expect(field(page).locator('blockquote')).toHaveText('calme')
  await page.getByTestId('format-quote').click()
  await expect(field(page).locator('blockquote')).toHaveCount(0)
  await page.getByTestId('format-quote').click()
  await page.getByTestId('format-list').click()
  await expect(field(page).locator('blockquote')).toHaveCount(0)
  await expect(field(page).locator('li')).toHaveText('calme')
  await page.getByTestId('format-list').click()
  await send(page, sent)
  expect(bodyOf(sent)).toBe('calme')
})

test('pasting keeps only plain text', async ({ page }) => {
  const sent = await open(page)
  const asked: string[] = []
  page.on('request', (request) => asked.push(request.url()))
  await field(page).click()
  await page.keyboard.type('Vu : ')
  await paste(
    field(page),
    '<h1 style="color:red">Titre</h1><img src="/piege.png" onerror="window.pwned=1"><script>window.pwned=1</script><a href="javascript:alert(1)">lien</a>',
    'Titre <b>brut</b>\r\nligne deux',
  )
  await expect(field(page).locator('h1, img, script, a, b, [style]')).toHaveCount(0)
  await expect(field(page)).toContainText('Titre <b>brut</b>')
  // Le soulignement n'existe pas dans notre balisage.
  await page.keyboard.press('ControlOrMeta+a')
  await page.keyboard.press('ControlOrMeta+u')
  await expect(field(page).locator('u, [style]')).toHaveCount(0)
  await send(page, sent)
  expect(bodyOf(sent)).toBe('Vu : Titre <b>brut</b>\nligne deux')
  await expect(page.getByTestId('message').last().locator('b')).toHaveCount(0)
  expect(await page.evaluate(() => 'pwned' in window)).toBe(false)
  expect(asked.filter((url) => url.includes('piege'))).toEqual([])
})

test('a real copy of a formatted message pastes as plain text', async ({
  page,
  browserName,
  isMobile,
}) => {
  // WebKit sans écran écrit dans le presse-papiers de la machine : on ne le touche pas.
  // Au téléphone, un appui long ouvre les actions : le texte se copie par « Copier le texte ».
  test.skip(browserName === 'webkit' || isMobile)
  const sent = await open(page, message('m-1', 1, '**Rendez-vous** à *8 h*'))
  await page.getByTestId('message').locator('.message-text').selectText()
  await page.keyboard.press('ControlOrMeta+c')
  await field(page).click()
  await page.keyboard.press('ControlOrMeta+v')
  await expect(field(page)).toHaveText('Rendez-vous à 8 h')
  await expect(field(page).locator('b, strong, i, em, p, [style], [class]')).toHaveCount(0)
  await send(page, sent)
  expect(bodyOf(sent)).toBe('Rendez-vous à 8 h')
})

test('undo works, then a mention is chosen with the keyboard', async ({ page }) => {
  const sent = await open(page)
  await field(page).click()
  await page.keyboard.type('Bonjour')
  await paste(field(page), '', ' à tous')
  await expect(field(page)).toHaveText('Bonjour à tous')
  await page.keyboard.press('ControlOrMeta+z')
  await expect(field(page)).toHaveText('Bonjour')
  await page.keyboard.press('ControlOrMeta+a')
  await page.keyboard.press('ControlOrMeta+b')
  await expect(field(page).locator('b')).toHaveCount(1)
  await page.keyboard.press('ControlOrMeta+z')
  await expect(field(page).locator('b')).toHaveCount(0)
  await page.keyboard.press('End')

  await page.keyboard.type(' @nd')
  const option = page.getByTestId('mention-option')
  await expect(option).toHaveCount(1)
  // Le lecteur d'écran suit la proposition choisie.
  await expect(field(page)).toHaveAttribute('aria-activedescendant', `mention-${OTHER}`)
  await page.keyboard.press('Tab')
  await expect(field(page)).toContainText('Bonjour @Marc Ndong')
  await expect(option).toHaveCount(0)
  await page.getByTestId('open-mentions').click()
  await page.getByRole('option', { name: '@tous' }).click()
  await page.keyboard.type('merci')
  await send(page, sent)
  expect(bodyOf(sent)).toBe(`Bonjour @{${OTHER}} @{all} merci`)
})

test('keyboard alone: format, priority, send', async ({ page }) => {
  const sent = await open(page)
  await field(page).focus()
  await page.keyboard.type('Pneu crevé')
  await page.getByTestId('open-format').focus()
  await page.keyboard.press('Enter')
  await field(page).focus()
  await page.keyboard.press('ControlOrMeta+a')
  await page.getByTestId('format-bold').focus()
  await page.keyboard.press('Enter')
  // Le bouton rend la main au texte.
  await expect(field(page)).toBeFocused()
  await expect(field(page).locator('b')).toHaveText('Pneu crevé')

  const priority = page.getByTestId('message-priority-choice')
  await expect(priority).toHaveAccessibleName('Priorité du message : Normal')
  await priority.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('menuitemradio', { name: /Normal/ })).toBeFocused()
  await page.keyboard.press('ArrowUp')
  await expect(page.getByRole('menuitemradio', { name: /Urgent/ })).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(page.getByTestId('message-priority-choice-menu')).toBeHidden()
  await expect(priority).toBeFocused()
  await page.keyboard.press('Enter')
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Enter')
  await expect(priority).toHaveAccessibleName('Priorité du message : Important')
  await page.getByTestId('message-send').focus()
  await page.keyboard.press('Enter')
  await expect.poll(() => sent.length).toBe(1)
  expect(sent[0]?.body).toMatchObject({ body: '**Pneu crevé**', priority: 'important' })
  // Le message suivant redevient normal.
  await expect(priority).toHaveAccessibleName('Priorité du message : Normal')
})

test('a format applies to the words selected just before', async ({ page }) => {
  const sent = await open(page)
  await field(page).click()
  await page.keyboard.type('Pneu crevé')
  await page.getByTestId('open-format').click()
  // Tout dans la même tâche : le navigateur n'a pas encore annoncé la nouvelle sélection.
  await page.evaluate(() => {
    const text = document.querySelector<HTMLElement>('[data-testid=message-field]')
    const bold = document.querySelector<HTMLElement>('[data-testid=format-bold]')
    if (!text) return
    text.focus()
    getSelection()?.selectAllChildren(text)
    bold?.focus()
    bold?.click()
  })
  await expect(field(page).locator('b')).toHaveText('Pneu crevé')
  await send(page, sent)
  expect(bodyOf(sent)).toBe('**Pneu crevé**')
})

test('at rest one bubble and one button; the tools come while writing', async ({ page }) => {
  await open(page)
  const pills = page.getByTestId('composer-pills')
  await expect(pills).toHaveCount(0)
  await photo(page, 'barre-repos')
  await field(page).click()
  await expect(pills).toBeVisible()
  await expect(page.getByTestId('send-later')).toHaveCount(0)
  await page.keyboard.type('Le véhicule 12 est bloqué à Owendo.')
  await photo(page, 'barre-ecrire')
  await page.getByTestId('send-later').click()
  await expect(page.getByTestId('schedule')).toBeVisible()
  await page.getByTestId('dialog-close').click()

  await page.getByTestId('message-priority-choice').click()
  await photo(page, 'priorite')
  await page.getByTestId('message-priority-choice-urgent').click()
  await expect(page.getByTestId('message-priority-choice')).toHaveText(/Urgent/)
  await photo(page, 'urgent')
  await page.getByTestId('message-priority-choice').click()
  await page.getByTestId('message-priority-choice-normal').click()
  await expect(page.getByTestId('message-priority-choice')).toHaveText(/Normal/)
  const wide = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(wide).toBeLessThanOrEqual(0)
  // Texte parti, ailleurs dans la page : la barre revient au repos.
  await field(page).fill('')
  await page.getByRole('log').click({ position: { x: 5, y: 5 } })
  await expect(pills).toHaveCount(0)
})

test('the bubble grows up to five lines, then scrolls', async ({ page }) => {
  await open(page)
  const height = async () => (await field(page).boundingBox())?.height ?? 0
  const one = await height()
  await field(page).click()
  await paste(field(page), '', 'a\nb\nc')
  const three = await height()
  expect(three).toBeGreaterThan(one)
  await paste(field(page), '', '\nd\ne\nf\ng\nh\ni')
  const nine = await height()
  expect(nine).toBeGreaterThan(three)
  expect(nine).toBeLessThan(170)
  expect(await field(page).evaluate((e) => e.scrollHeight > e.clientHeight)).toBe(true)
})

test('a message too long is not sent', async ({ page }) => {
  const sent = await open(page)
  await field(page).click()
  await paste(field(page), '', 'a'.repeat(4001))
  await expect(page.getByTestId('composer')).toContainText('1 caractère de trop')
  await expect(page.getByTestId('message-send')).toBeDisabled()
  await page.keyboard.press('Backspace')
  await send(page, sent)
  expect(String(bodyOf(sent))).toHaveLength(4000)
})

test('a poll shows its results before and after my answer, then closes', async ({ page }) => {
  await open(page, message(POLL, 1, 'Quel jour ?', { poll: poll([OTHER], []) }))
  const votes: unknown[] = []
  await page.route(`**/api/messaging/messages/${POLL}/vote`, (route) => {
    votes.push(route.request().postDataJSON())
    return route.fulfill({
      json: message(POLL, 1, 'Quel jour ?', { poll: poll([OTHER], [ME]) }),
    })
  })
  await page.route(`**/api/messaging/messages/${POLL}/close-poll`, (route) =>
    route.fulfill({
      json: message(POLL, 1, 'Quel jour ?', {
        poll: poll([OTHER], [ME], '2026-12-23T17:00:00Z'),
      }),
    }),
  )
  const options = page.getByTestId('poll-option')
  await expect(options.nth(0)).toContainText('100 %')
  await expect(options.nth(1)).toContainText('0 %')
  await expect(page.getByTestId('poll-turnout')).toHaveText('1 personne a voté sur 9')
  await photo(page, 'sondage-avant')

  await options.nth(1).click()
  await expect(options.nth(1)).toHaveAttribute('aria-pressed', 'true')
  await expect(options.nth(0)).toHaveAttribute('aria-pressed', 'false')
  await expect(options.nth(1)).toContainText('50 %')
  await expect(page.getByTestId('poll-hint')).toContainText('Vendredi midi')
  expect(votes).toEqual([{ option_id: 'vendredi' }])
  // Le score finit de glisser avant la capture.
  await page.mouse.move(0, 0)
  await expect
    .poll(() =>
      page.locator('.poll-fill').evaluateAll((all) => new Set(all.map((e) => e.clientWidth)).size),
    )
    .toBe(1)
  await photo(page, 'sondage-apres')
  // Le nom des votants : à la demande seulement.
  await expect(page.getByTestId('poll')).not.toContainText('Marc Ndong')
  await page.getByTestId('poll-voters').click()
  await expect(page.getByTestId('poll-voters-list')).toContainText('Marc Ndong')
  await page.getByTestId('dialog-close').click()

  await page.getByTestId('poll-close').click()
  await page.getByTestId('poll-close-confirm').click()
  await expect(page.getByTestId('poll-closed')).toBeVisible()
  await expect(page.getByTestId('poll').getByRole('button', { pressed: true })).toHaveCount(0)
  await expect(page.getByTestId('poll-hint')).toContainText('Égalité')
  await photo(page, 'sondage-ferme')
})

test('a sent or planned message is corrected with its formatting', async ({ page }) => {
  const body = `**Rendez-vous** @{${OTHER}}\n- gilets`
  await open(page, message('m-1', 1, body))
  const edits: unknown[] = []
  await page.route('**/api/messaging/messages/m-1/edit', (route) => {
    edits.push(route.request().postDataJSON())
    return route.fulfill({ json: message('m-1', 1, body, { edited: true }) })
  })
  await openActions(page.getByTestId('message'))
  await page.getByTestId('message-edit').click()
  await expect(field(page).locator('b')).toHaveText('Rendez-vous')
  await expect(field(page).locator('li')).toHaveText('gilets')
  await expect(field(page)).toContainText('@Marc Ndong')
  await expect(field(page)).not.toContainText('*')
  await field(page).focus()
  await page.keyboard.press('ControlOrMeta+End')
  await page.keyboard.type(' jaunes')
  await page.getByTestId('message-send').click()
  await expect.poll(() => edits).toEqual([{ body: `${body} jaunes` }])

  const planned = {
    id: 'p-1',
    conversation_id: TALK,
    body,
    priority: 'normal',
    send_at: '2099-01-01T08:00:00Z',
    state: 'waiting',
  }
  await page.route('**/api/messaging/later', (route) =>
    route.fulfill({ json: { scheduled: [planned], reminders: [] } }),
  )
  await page.route('**/api/messaging/scheduled/p-1/edit', (route) => {
    edits.push(route.request().postDataJSON())
    return route.fulfill({ json: planned })
  })
  const back = page.getByTestId('thread-back')
  if (await back.isVisible()) await back.click()
  await page.getByTestId('own-menu').click()
  await page.getByTestId('open-later').click()
  await expect(page.getByTestId('scheduled').locator('strong', { hasText: 'Rendez' })).toBeVisible()
  await page.getByTestId('scheduled-edit').click()
  await expect(page.getByTestId('scheduled-body').locator('b')).toHaveText('Rendez-vous')
  await photo(page, 'modifier-prevu')
  await page.getByTestId('scheduled-next').click()
  await page.getByTestId('when-tomorrow').click()
  await expect.poll(() => edits.length).toBe(2)
  expect(edits[1]).toMatchObject({ body })
})

test('what is typed while a message leaves is the next message', async ({ page }) => {
  const sent = await open(page)
  let leave = () => {}
  const held = new Promise<void>((resolve) => (leave = resolve))
  await page.route(`**/api/messaging/conversations/${TALK}/messages`, async (route) => {
    if (route.request().method() === 'POST') await held
    await route.fallback()
  })
  await field(page).click()
  await page.keyboard.type('Premier')
  await page.getByTestId('message-send').click()
  await expect(field(page)).toHaveText('')
  await field(page).click()
  await page.keyboard.type('Deuxième')
  // Il part aussitôt, mais après le premier : l'ordre des messages est gardé.
  await page.getByTestId('message-send').click()
  await expect(field(page)).toHaveText('')
  await expect(page.locator('[data-tick="sending"]')).toHaveCount(2)
  expect(sent).toHaveLength(0)
  leave()
  await expect.poll(() => sent.map((s) => s.body.body)).toEqual(['Premier', 'Deuxième'])
  await expect(page.locator('[data-tick="sending"]')).toHaveCount(0)
})

test('a message that did not leave comes back, before what was typed since', async ({ page }) => {
  const sent = await open(page)
  let leave = () => {}
  const held = new Promise<void>((resolve) => (leave = resolve))
  const path = `**/api/messaging/conversations/${TALK}/messages`
  await page.route(path, async (route) => {
    if (route.request().method() !== 'POST') return route.fallback()
    await held
    return route.fulfill({ status: 503, json: {} })
  })
  await field(page).click()
  await page.keyboard.type('Rendez-vous @nd')
  await page.getByTestId('mention-option').first().click()
  await page.getByTestId('message-send').click()
  await expect(field(page)).toHaveText('')
  await field(page).click()
  await page.keyboard.type('à midi')
  leave()
  await expect(page.getByRole('alert').first()).toBeVisible()
  await expect(field(page)).toContainText('Rendez-vous @')
  await expect(field(page)).toContainText('à midi')
  await page.unroute(path)
  await send(page, sent)
  // La mention vise toujours la personne, pas seulement son nom.
  expect(bodyOf(sent)).toMatch(/^Rendez-vous @\S*[0-9a-f-]{36}\S*\s*\nà midi$/)
})

// Un sondage tenu par un faux serveur : les réponses s'y gardent, le test peut les retenir.
async function livePoll(page: Page) {
  await page.addInitScript(() => {
    class Stream extends EventTarget {
      static readonly CLOSED = 2
      readyState = 1
      onmessage: ((event: { data: string }) => void) | null = null
      onerror = null
      constructor() {
        super()
        Object.assign(window, {
          deliver: (event: object) => this.onmessage?.({ data: JSON.stringify(event) }),
        })
      }
      close() {}
    }
    Object.assign(window, { EventSource: Stream })
  })
  const server = {
    first: [OTHER],
    second: [] as string[],
    votes: [] as (string | null)[],
    refuse: false,
    held: Promise.resolve(),
  }
  const now = () => message(POLL, 1, 'Quel jour ?', { poll: poll(server.first, server.second) })
  await open(page, now())
  await page.route(`**/api/messaging/conversations/${TALK}/messages**`, (route) =>
    route.fulfill({
      json: { messages: [now()], has_older: false, has_newer: false },
    }),
  )
  await page.route(`**/api/messaging/messages/${POLL}/vote`, async (route) => {
    const { option_id } = route.request().postDataJSON() as { option_id: string | null }
    server.votes.push(option_id)
    await server.held
    if (server.refuse) return route.fulfill({ status: 500, json: {} })
    server.first = server.first.filter((id) => id !== ME)
    server.second = server.second.filter((id) => id !== ME)
    if (option_id === 'jeudi') server.first.push(ME)
    if (option_id === 'vendredi') server.second.push(ME)
    return route.fulfill({ json: now() })
  })
  return server
}

test('my vote moves the bar at once, then I change it and withdraw it', async ({ page }) => {
  const server = await livePoll(page)
  const options = page.getByTestId('poll-option')
  // Avant de voter : barre, nombre et pourcentage déjà là.
  await expect(options.nth(0)).toContainText('1 vote')
  await expect(options.nth(0)).toContainText('100 %')

  let answer = () => {}
  server.held = new Promise<void>((resolve) => (answer = resolve))
  await options.nth(1).click()
  // Le serveur n'a pas encore répondu.
  await expect(options.nth(1)).toHaveAttribute('aria-pressed', 'true')
  await expect(options.nth(1)).toContainText('50 %')
  await expect(page.getByTestId('poll-turnout')).toContainText('2 personnes')
  // Des clics rapides : un seul envoi à la fois, et le dernier choix l'emporte.
  await options.nth(0).click()
  await options.nth(1).click()
  await options.nth(0).click()
  expect(server.votes).toEqual(['vendredi'])
  answer()
  await expect.poll(() => server.votes).toEqual(['vendredi', 'jeudi'])
  await expect(options.nth(0)).toContainText('2 votes')
  await expect(options.nth(0)).toHaveAttribute('aria-pressed', 'true')

  // Le même choix, de nouveau : le vote est retiré.
  await options.nth(0).click()
  await expect.poll(() => server.votes.at(-1)).toBe(null)
  await expect(options.nth(0)).toContainText('1 vote')
  await expect(options.nth(0)).toHaveAttribute('aria-pressed', 'false')
  await expect(page.getByTestId('poll-turnout')).toContainText('1 personne')
})

test('a vote that does not pass goes back to what the server holds', async ({ page }) => {
  const server = await livePoll(page)
  server.refuse = true
  const options = page.getByTestId('poll-option')
  await options.nth(1).click()
  await expect(page.getByRole('alert')).toBeVisible()
  await expect(options.nth(1)).toHaveAttribute('aria-pressed', 'false')
  await expect(options.nth(1)).toContainText('0 %')
})

test('the votes of others arrive without reloading', async ({ page }) => {
  const server = await livePoll(page)
  const options = page.getByTestId('poll-option')
  await expect(options.nth(1)).toContainText('0 vote')
  server.first = []
  server.second = [OTHER]
  await page.evaluate(
    (event) => (window as unknown as { deliver: (e: object) => void }).deliver(event),
    { kind: 'changed', conversation: TALK, message: POLL, by: OTHER },
  )
  await expect(options.nth(1)).toContainText('100 %')
  await expect(options.nth(0)).toContainText('0 %')
})

// --- Glisser pour répondre (demandé par le porteur le 24/12/2026) ---

/** Un vrai doigt (protocole du navigateur) : défilement et gestes se départagent comme au
 * téléphone. */
async function slide(page: Page, dx: number, dy = 0, during?: () => Promise<void>) {
  const box = await page.getByTestId('message').first().boundingBox()
  if (!box) throw new Error('message introuvable')
  const touch = await page.context().newCDPSession(page)
  const at = (step: number) => ({
    touchPoints: [{ x: box.x + 90 + (dx * step) / 8, y: box.y + box.height / 2 + (dy * step) / 8 }],
  })
  await touch.send('Input.dispatchTouchEvent', { type: 'touchStart', ...at(0) })
  for (let step = 1; step <= 8; step += 1)
    await touch.send('Input.dispatchTouchEvent', { type: 'touchMove', ...at(step) })
  await during?.()
  await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
}

test('sliding a message to the right answers it', async ({ page }) => {
  test.skip(test.info().project.name !== 'telephone', 'geste du doigt, protocole de Chromium')
  const sent = await open(page)
  const row = page.getByTestId('message').first()
  const banner = page.locator('.composer-context')

  // Trop court, vers la gauche, ou en faisant défiler : rien.
  for (const [dx, dy] of [
    [35, 0],
    [-120, 0],
    [40, 160],
  ] as const) {
    await slide(page, dx, dy)
    await expect(row).not.toHaveAttribute('data-swipe')
    await expect(banner).toHaveCount(0)
  }

  await slide(page, 120, 6, async () => {
    await expect(row).toHaveAttribute('data-swipe', 'ready')
    // Le message suit le doigt sans élargir la page.
    const extra = await page
      .getByRole('log')
      .evaluate((area) => area.scrollWidth - area.clientWidth)
    expect(extra).toBeLessThanOrEqual(0)
    if (process.env.JINI_SCREENSHOTS)
      await page.screenshot({ path: `${process.env.JINI_SCREENSHOTS}/swipe.png` })
  })
  await expect(row).not.toHaveAttribute('data-swipe')
  await expect(banner).toBeVisible()
  await expect(field(page)).toBeFocused()
  await page.keyboard.type('Oui')
  await send(page, sent)
  expect(sent.at(-1)?.body.reply_to).toBe('m-1')
})
