// Messagerie (SPEC §6.L, #191), sans rien simuler : deux personnes du jeu de démonstration, deux
// navigateurs, le vrai temps réel à travers Caddy. Les droits et le périmètre sont vérifiés par
// test_messaging.py ; ici, ce que les deux personnes voient.
import { expect, test, type Browser, type Locator, type Page } from '@playwright/test'

import { signInAtZitadel } from '../zitadel.ts'

test.describe.configure({ mode: 'serial' })

const STATE = new URL('../.state/', import.meta.url).pathname.replace(/^\/([A-Z]:)/, '$1')
const PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
  'base64',
)

async function person(browser: Browser, user: string): Promise<Page> {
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

const inConversation = (page: Page) => page.getByTestId('thread')
const last = (page: Page) => page.getByTestId('message').last()

/** Ce qui n'est qu'à moi : sous ma photo. */
async function own(page: Page, entry: 'status' | 'saved' | 'later') {
  await page.getByTestId('own-menu').click()
  await page.getByTestId(`open-${entry}`).click()
}

/** Toujours la grande zone de saisie : celle d'une publication vient avant elle. */
async function write(page: Page, text: string) {
  await page.getByTestId('message-field').last().fill(text)
  await page.getByTestId('message-send').last().click()
}

/** Le crayon, puis « Nouveau message » ; chaque personne s'ajoute à la ligne « À ». */
async function newMessage(page: Page, ...people: string[]) {
  await page.getByTestId('open-new').click()
  await page.getByTestId('open-new-people').click()
  const form = page.getByTestId('new-conversation')
  await addPeople(form, ...people)
  return form
}

async function addPeople(form: Locator, ...people: string[]) {
  for (const person of people) {
    await form.getByTestId('people-search').fill(person)
    await form.getByTestId('person-add').filter({ hasText: person }).click()
  }
  await expect(form.getByTestId('person-picked')).toHaveCount(people.length)
}

/** Au téléphone, la conversation cache les listes. */
async function lists(page: Page, section: 'talks' | 'teams' | 'activity') {
  const back = page.getByTestId('thread-back')
  if (await back.isVisible()) await back.click()
  await page.getByTestId(`section-${section}`).click()
}

async function openTeam(page: Page, team: string) {
  await lists(page, 'teams')
  const back = page.getByTestId('team-back')
  if (await back.isVisible()) await back.click()
  await page.getByTestId('team').filter({ hasText: team }).click()
  await expect(page.getByTestId('team-open')).toContainText(team)
}

async function openChannel(page: Page, team: string, name = 'Général') {
  await openTeam(page, team)
  await page.getByTestId('channel').filter({ hasText: name }).click()
  await expect(page.getByTestId('thread-title')).toContainText(team)
}

test('two people talk, live', async ({ browser }, info) => {
  test.setTimeout(180_000)
  const name = `Essai ${info.project.name} ${Date.now()}`
  const one = await person(browser, 'salarie')
  const other = await person(browser, 'commercial')

  // Un groupe apparaît chez l'autre sans recharger.
  const form = await newMessage(one, 'Nadège Mouele', 'Ghislain Mbadinga')
  await form.locator('input[name=conversation-name]').fill(name)
  await form.getByTestId('new-conversation-send').click()
  await expect(inConversation(one)).toBeVisible()
  const entry = other.getByTestId('conversation').filter({ hasText: name })
  await expect(entry).toBeVisible()

  // Message mis en forme, avec du HTML qui reste du texte.
  await write(one, '**Rendez-vous** à 9 h <img src=x onerror=alert(1)> https://jini.test/a.')
  await expect(entry).toContainText('Rendez-vous')
  await entry.click()
  await expect(last(other).locator('strong', { hasText: 'Rendez-vous' })).toBeVisible()
  await expect(last(other).locator('img')).toHaveCount(0)
  await expect(last(other).locator('a')).toHaveAttribute('href', 'https://jini.test/a')
  await expect(last(other).locator('a')).toHaveAttribute('rel', /noopener/)
  // Lu par l'autre : « Vu » chez l'auteur.
  await expect(one.getByTestId('seen')).toBeVisible()

  // « Est en train d'écrire », puis une mention.
  await other.getByTestId('message-field').pressSequentially('Oui @Yann')
  await expect(one.getByTestId('typing')).toContainText('Nadège')
  await other.getByTestId('mention-option').click()
  await other.getByTestId('message-send').click()
  await expect(last(one).locator('.mention.me')).toHaveText('@Yannick Koumba')

  // Réaction, puis correction, visibles en face.
  await last(one).hover()
  await last(one).getByTestId('message-more').click()
  await one.getByTestId('react-thanks').click()
  await expect(last(other).getByTestId('reaction-thanks')).toBeVisible()
  await last(other).hover()
  await last(other).getByTestId('message-more').click()
  await other.getByTestId('message-edit').click()
  await write(other, 'Oui, à 10 h')
  await expect(last(one)).toContainText('Oui, à 10 h')
  await expect(last(one)).toContainText('modifié')

  // Une image, vue par l'autre.
  await one.getByTestId('message-files').setInputFiles({
    name: 'station.png',
    mimeType: 'image/png',
    buffer: PNG,
  })
  await expect(one.getByTestId('pending-file')).toBeVisible()
  await one.getByTestId('message-send').click()
  const image = last(other).getByTestId('message-file').locator('img')
  await expect(image).toBeVisible()
  await expect.poll(() => image.evaluate((el: HTMLImageElement) => el.naturalWidth)).toBe(1)

  // Recherche dans ses messages, puis retour au message trouvé.
  if (info.project.name === 'telephone') await other.getByTestId('thread-back').click()
  await other.getByTestId('message-search').fill('10 H')
  await other.getByTestId('search-hit').first().click()
  await expect(other.locator('.message.highlighted')).toContainText('à 10 h')

  // Supprimé : caché tout de suite chez l'autre.
  await last(one).hover()
  await last(one).getByTestId('message-more').click()
  await one.getByTestId('message-delete').click()
  await one.getByTestId('message-delete-confirm').click()
  await expect(last(other)).toContainText('Message supprimé')

  // Retirée du groupe, page ouverte : la conversation se ferme, et le message suivant n'arrive pas.
  await one.getByTestId('thread-title').click()
  const members = one.getByTestId('participant')
  await members.filter({ hasText: 'Mouele' }).getByTestId('remove-person').click()
  await expect(members).toHaveCount(2)
  await one.getByTestId('dialog-close').click()
  await expect(inConversation(other)).toHaveCount(0)
  await write(one, 'Entre nous')
  await expect(last(one)).toContainText('Entre nous')
  await other.getByTestId('message-search').fill('')
  await expect(entry).toHaveCount(0)
})

test('the unread counter follows on every page', async ({ browser }) => {
  test.setTimeout(120_000)
  const one = await person(browser, 'salarie')
  const other = await person(browser, 'commercial')
  await newMessage(one, 'Nadège Mouele')
  await one.getByTestId('new-conversation-send').click()
  await expect(inConversation(one)).toBeVisible()

  await other.goto('/account')
  const count = other.locator('a[href="/messagerie"] .count').locator('visible=true')
  const before = Number((await count.count()) ? await count.first().textContent() : 0)
  await write(one, `Bonjour ${Date.now()}`)
  await expect(count.first()).toBeVisible()
  expect(Number(await count.first().textContent())).toBeGreaterThanOrEqual(Math.max(1, before))
})

test('a reported message reaches the president, without the conversation', async ({
  browser,
}, info) => {
  test.skip(info.project.name === 'telephone', 'Même écran ; une connexion de plus suffit.')
  test.setTimeout(180_000)
  const one = await person(browser, 'salarie')
  const other = await person(browser, 'commercial')
  const president = await person(browser, 'president')
  await newMessage(one, 'Nadège Mouele')
  await one.getByTestId('new-conversation-send').click()
  const text = `Propos déplacés ${Date.now()}`
  await write(one, text)
  await expect(last(one)).toContainText(text)

  await other.getByTestId('conversation').filter({ hasText: 'Yannick Koumba' }).first().click()
  await expect(last(other)).toContainText(text)
  await last(other).hover()
  await last(other).getByTestId('message-more').click()
  await other.getByTestId('message-report').click()
  await other.locator('input[name=report-reason]').fill('Insulte')
  await other.getByTestId('message-report-send').click()
  await expect(other.getByRole('status').filter({ hasText: 'signalé' })).toBeVisible()

  await president.reload()
  await expect(president.getByTestId('open-reports').locator('.count')).toHaveText('1')
  await expect(
    president.getByTestId('conversation').filter({ hasText: 'Propos déplacés' }),
  ).toHaveCount(0)
  await president.getByTestId('open-reports').click()
  await president.getByTestId('report-line').first().click()
  await expect(president.locator('.reported')).toContainText(text)
  await president.screenshot({ path: 'test-results/signalement.png' })
  await president.locator('input[name=outcome]').fill('Rappel des règles')
  await president.getByTestId('report-close').click()
  await expect(president.getByTestId('report-line').first()).toContainText('Traité')
})

test('a card, a forward, a saved message and a status', async ({ browser }, info) => {
  test.setTimeout(180_000)
  const phone = info.project.name === 'telephone'
  const one = await person(browser, 'salarie')
  const other = await person(browser, 'commercial')
  const text = `Carte ${info.project.name} ${Date.now()}`

  // Depuis la fiche de la dépense, vers le canal de toute l'entreprise.
  await one.goto('/expenses')
  await one.getByTestId('expenses').locator('button.record').first().click()
  const sheet = one.getByTestId('expense-sheet')
  const title = await sheet.locator('h2').first().innerText()
  await sheet.getByTestId('share').click()
  const share = one.getByTestId('send-to')
  await share.getByTestId('send-to-search').fill('Général')
  // Chaque équipe a son canal « Général » : celui de toute l'entreprise.
  await share.getByRole('radio', { name: "Toute l'entreprise" }).check()
  await share.locator('input[name=send-to-text]').fill(text)
  await share.getByTestId('send-to-send').click()
  await expect(share.getByTestId('send-to-done')).toBeVisible()
  await share.getByRole('link').click()
  await expect(last(one)).toContainText(text)
  await expect(last(one).getByTestId('card')).toContainText(title)

  // L'autre personne reçoit le message, sans rien de la dépense.
  await other.getByTestId('conversation').filter({ hasText: text }).click()
  await expect(last(other)).toContainText(text)
  await expect(last(other).getByTestId('card-closed')).toBeVisible()
  await expect(other.getByText(title)).toHaveCount(0)

  // Elle le transfère en privé, et le garde pour plus tard.
  const act = async (page: Page, action: string) => {
    await last(page).hover()
    await last(page).getByTestId('message-more').click()
    await page.getByTestId(action).click()
  }
  await act(other, 'message-save')
  await expect(last(other)).toContainText('Enregistré')
  await act(other, 'message-forward')
  await other.getByTestId('send-to-search').fill('Koumba')
  await other.getByTestId('send-to').getByRole('radio').first().check()
  await other.getByTestId('send-to-send').click()
  await other.getByTestId('send-to').getByRole('link').click()
  await expect(last(other).getByTestId('message-forwarded')).toContainText('Yannick Koumba')
  // Un message privé ne se transfère pas.
  await last(other).hover()
  await last(other).getByTestId('message-more').click()
  await expect(other.getByTestId('message-forward')).toHaveCount(0)
  await other.getByTestId('dialog-close').click()

  // Un message urgent, visible en face avec le statut de son auteur.
  await other.getByTestId('message-priority-choice').click()
  await other.getByTestId('message-priority-choice-urgent').click()
  await write(other, `Urgent ${text}`)
  await expect(last(other).getByTestId('message-priority')).toHaveText('Urgent')
  if (phone) await other.getByTestId('thread-back').click()
  await own(other, 'status')
  await other.locator('input[name=status-text]').fill('En rendez-vous')
  await other.getByTestId('status-save').click()
  await expect(other.getByTestId('own-status')).toContainText('En rendez-vous')
  await one.goto('/messagerie')
  const entry = one.getByTestId('conversation').filter({ hasText: `Urgent ${text}` })
  await expect(entry).toContainText('En rendez-vous')
  await entry.click()
  await expect(last(one).getByTestId('message-priority')).toHaveText('Urgent')
  await one.screenshot({ path: `test-results/prive-${info.project.name}.png` })

  // La liste des messages gardés ramène au message.
  await own(other, 'saved')
  await other.screenshot({ path: `test-results/gardes-${info.project.name}.png` })
  await other
    .getByTestId('saved-message')
    .filter({ hasText: text })
    .locator('button')
    .first()
    .click()
  await expect(other.locator('.message.highlighted')).toContainText(text)
  await other.screenshot({ path: `test-results/canal-${info.project.name}.png` })

  // La carte ouvre la fiche, pour qui la voit.
  if (phone) await one.getByTestId('thread-back').click()
  await one.getByTestId('conversation').filter({ hasText: text }).last().click()
  await one.getByTestId('card').last().click()
  await expect(one.getByTestId('expense-sheet')).toContainText(title)
  await one.screenshot({ path: `test-results/fiche-${info.project.name}.png` })
  if (phone) await other.getByTestId('thread-back').click()
  await own(other, 'status')
  await other.getByTestId('status-clear').click()
  await expect(other.getByTestId('own-status')).not.toContainText('En rendez-vous')
})

/** « Répondre » : au survol, ou dans les actions du message au téléphone. */
async function answer(message: Locator, phone: boolean) {
  if (!phone) {
    await message.getByTestId('message').first().hover()
    await message.getByTestId('message-answer').first().click()
    return
  }
  await message.getByTestId('message-more').first().click()
  await message.page().getByTestId('message-reply').click()
}

test('a topic with its replies, then a poll', async ({ browser }, info) => {
  test.setTimeout(180_000)
  const one = await person(browser, 'salarie')
  const other = await person(browser, 'commercial')
  const text = `Navette ${info.project.name} ${Date.now()}`
  const post = (page: Page) => page.getByTestId('post').filter({ hasText: text })

  // Le canal de toute l'entreprise, chez les deux personnes.
  await openChannel(one, "Toute l'entreprise")
  await one.getByTestId('add-title').click()
  await one.getByTestId('topic-title').fill(`Sujet ${text}`)
  await write(one, text)
  await expect(post(one).getByTestId('message-title')).toHaveText(`Sujet ${text}`)
  await openChannel(other, "Toute l'entreprise")
  await expect(other.getByTestId('topic-chip').filter({ hasText: text })).toBeVisible()

  // Une réponse reste sous son message, chez les deux personnes, et se signale dans la discussion.
  await expect(post(other).getByTestId('message-field')).toHaveCount(0)
  await answer(post(other), info.project.name === 'telephone')
  await post(other).getByTestId('message-field').fill(`Réponse ${text}`)
  await post(other).getByTestId('message-send').click()
  await expect(post(one)).toHaveCount(1)
  await expect(post(one).getByTestId('replies-toggle')).toContainText(`Réponse ${text}`)
  await expect(post(one).getByTestId('replies-new')).toHaveText('1 nouvelle')
  const notice = one.getByTestId('reply-notice').filter({ hasText: `Sujet ${text}` })
  await expect(notice).toContainText('a répondu dans')
  await notice.click()
  await expect(post(one).getByTestId('replies')).toContainText(`Réponse ${text}`)
  // Lue : la pastille du bandeau disparaît.
  await expect(
    one.getByTestId('topic-chip').filter({ hasText: text }).locator('.count'),
  ).toHaveCount(0)
  await post(one).getByTestId('message-field').fill(`Merci ${text}`)
  await post(one).getByTestId('message-send').click()
  await expect(post(other).getByTestId('replies')).toContainText(`Merci ${text}`)
  await one.screenshot({ path: `test-results/publication-${info.project.name}.png` })

  // Repliées, puis retrouvées par la recherche.
  await post(other).getByTestId('replies-toggle').click()
  await expect(post(other).getByTestId('replies')).toHaveCount(0)
  await lists(other, 'talks')
  await other.getByTestId('message-search').fill(`Merci ${text}`)
  await other.getByTestId('search-hit').first().click()
  await expect(other.locator('.message.highlighted')).toContainText('Merci')

  // Un sondage : une réponse par personne, visible en face, puis la clôture.
  await one.getByTestId('message-plus').last().click()
  await one.getByTestId('message-plus-poll').last().click()
  const form = one.getByTestId('new-poll')
  await form.locator('input[name=poll-question]').fill(`Quel jour ? ${text}`)
  await form.locator('input[name=poll-option-1]').fill('Lundi')
  await form.locator('input[name=poll-option-2]').fill('Mardi')
  await form.getByTestId('poll-add-option').click()
  await form.locator('input[name=poll-option-3]').fill('Mercredi')
  await one.screenshot({ path: `test-results/nouveau-sondage-${info.project.name}.png` })
  await form.getByTestId('poll-send').click()
  const options = (page: Page) => last(page).getByTestId('poll-option')
  await expect(options(other)).toHaveCount(3)
  await options(other).nth(0).click()
  await expect(options(other).nth(0)).toHaveAttribute('aria-pressed', 'true')
  await options(other).nth(1).click()
  await expect(options(other).nth(0)).toHaveAttribute('aria-pressed', 'false')
  await last(one).getByTestId('poll-voters').click()
  await expect(one.getByTestId('poll-voters-list')).toContainText('Nadège Mouele')
  await one.getByTestId('dialog-close').click()
  await options(one).nth(1).click()
  await expect(options(other).nth(1)).toContainText('100 %')
  await expect(last(other).getByTestId('poll-close')).toHaveCount(0)
  await other.screenshot({ path: `test-results/sondage-${info.project.name}.png` })
  await last(one).getByTestId('poll-close').click()
  await last(one).getByTestId('poll-close-confirm').click()
  await expect(last(other).getByTestId('poll-closed')).toBeVisible()
  await expect(last(other).getByTestId('poll').getByRole('button', { pressed: true })).toHaveCount(
    0,
  )
})

test('the tabs of a department show each person what they may see', async ({ browser }, info) => {
  test.setTimeout(180_000)
  const employee = await person(browser, 'salarie')
  const head = await person(browser, 'chef-pole')
  const title = `Pneus ${info.project.name} ${Date.now()}`

  // Une dépense du salarié attend la validation de son responsable.
  const { csrf_token } = await (await employee.request.get('/api/auth/session')).json()
  const view = await (await employee.request.get('/api/expenses')).json()
  const created = await employee.request.post('/api/expenses', {
    headers: { 'X-CSRF-Token': csrf_token },
    data: {
      department_id: view.departments[0].id,
      category_id: view.categories[0].id,
      amount: '18000',
      currency: 'XAF',
      spent_on: new Date().toISOString().slice(0, 10),
      description: title,
      rationale: 'Remplacer deux pneus usés',
      paid_by: 'company',
    },
  })
  expect(created.status()).toBe(201)

  // Le salarié : les documents du pôle, ni budget ni dépenses à valider.
  await openChannel(employee, 'Opérations')
  await expect(employee.getByTestId('tab-budget')).toHaveCount(0)
  await expect(employee.getByTestId('tab-expenses')).toHaveCount(0)
  await employee.getByTestId('tab-documents').click()
  await expect(employee.getByTestId('tab-document').first()).toBeVisible()
  await employee.screenshot({ path: `test-results/onglet-documents-${info.project.name}.png` })

  // La responsable : le budget, puis la validation dans la fiche habituelle.
  await openChannel(head, 'Opérations')
  await head.getByTestId('tab-budget').click()
  await expect(head.getByTestId('tab-budget-content').getByRole('heading')).toContainText('Budget')
  await head.getByTestId('tab-expenses').click()
  const row = head.getByTestId('tab-expense').filter({ hasText: title })
  await row.getByRole('button').click()
  await head.getByTestId('expense-approve').click()
  await expect(row).toHaveCount(0)

  // Retour à la discussion : les messages et la saisie reviennent.
  await head.getByTestId('tab-talk').click()
  await expect(head.getByTestId('message-field')).toBeVisible()
})

test('a message planned for later, then a reminder', async ({ browser }, info) => {
  test.setTimeout(240_000)
  const one = await person(browser, 'salarie')
  const other = await person(browser, 'commercial')
  const text = `Plus tard ${info.project.name} ${Date.now()}`
  await openChannel(other, "Toute l'entreprise")
  await openChannel(one, "Toute l'entreprise")

  // Prévu pour demain : rien ne part.
  await one.getByTestId('message-field').fill(text)
  await one.getByTestId('message-plus').last().click()
  await one.getByTestId('message-plus-later').last().click()
  await one.screenshot({ path: `test-results/plus-tard-${info.project.name}.png` })
  await one.getByTestId('when-tomorrow').click()
  await expect(one.getByTestId('planned')).toBeVisible()
  await expect(one.getByTestId('message-field')).toHaveText('')

  // Finalement tout de suite : le worker l'envoie dans la minute.
  await one.goto('/messagerie')
  await own(one, 'later')
  const planned = one.getByTestId('scheduled').filter({ hasText: text })
  await expect(planned).toHaveAttribute('data-state', 'waiting')
  await one.screenshot({ path: `test-results/a-venir-${info.project.name}.png` })
  await planned.getByTestId('scheduled-now').click()
  await expect(last(other)).toContainText(text, { timeout: 100_000 })

  // « Me le rappeler », puis plus de rappel.
  await last(other).hover()
  await last(other).getByTestId('message-more').click()
  await other.getByTestId('message-remind').click()
  await other.getByTestId('when-tomorrow').click()
  await other.goto('/messagerie')
  await own(other, 'later')
  const reminder = other.getByTestId('reminder').filter({ hasText: text })
  await expect(reminder).toBeVisible()
  await reminder.getByTestId('reminder-done').click()
  await expect(reminder).toHaveCount(0)
})

test('extend a private conversation, then full screen, panel and window', async ({
  browser,
}, info) => {
  test.setTimeout(180_000)
  const phone = info.project.name === 'telephone'
  const one = await person(browser, 'salarie')
  const other = await person(browser, 'commercial')
  const text = `Avant le partage ${info.project.name} ${Date.now()}`

  const form = await newMessage(one, 'Nadège Mouele')
  await form.getByTestId('new-conversation-send').click()
  await write(one, text)
  await expect(last(one)).toContainText(text)

  // Un nouveau groupe, sans nom ; l'historique choisi est annoncé à l'autre personne.
  await one.getByTestId('open-add-people').click()
  const add = one.getByTestId('add-people')
  const history = add.getByTestId('history-choice')
  await expect(history.locator('input[value=none]')).toBeChecked()
  await add.getByTestId('person-add').first().click()
  await history.locator('input[value=shared]').check()
  await add.getByTestId('add-people-send').click()
  await expect(one.getByTestId('shared-notice')).toBeVisible()
  await write(one, `Groupe ${text}`)
  await expect(last(one)).toContainText(`Groupe ${text}`)
  await other
    .getByTestId('conversation')
    .filter({ hasText: `Groupe ${text}` })
    .click()
  await other.getByTestId('shared-notice').getByTestId('open-shared').click()
  await expect(other.getByTestId('former-message').filter({ hasText: text })).toBeVisible()
  await other.getByTestId('dialog-close').click()

  // Au téléphone, un seul affichage.
  if (phone) {
    await expect(one.getByTestId('display-full')).toBeHidden()
    return
  }
  await one.goto('/expenses')
  await one.locator('a[href="/messagerie"]').locator('visible=true').first().click()
  await expect(one.getByTestId('rail-leave')).toBeVisible()
  await one
    .getByTestId('conversation')
    .filter({ hasText: `Groupe ${text}` })
    .click()
  await expect(last(one)).toContainText(`Groupe ${text}`)
  await one.getByTestId('display-panel').click()
  const panel = one.getByTestId('messaging-panel')
  await expect(one).toHaveURL(/\/expenses$/)
  await expect(panel.getByTestId('thread')).toContainText(`Groupe ${text}`)
  await one.screenshot({ path: `test-results/panneau-${info.project.name}.png` })

  const [apart] = await Promise.all([
    one.waitForEvent('popup'),
    panel.getByTestId('thread').getByTestId('display-window').click(),
  ])
  await expect(apart.getByTestId('thread')).toContainText(`Groupe ${text}`)
  await expect(panel).toHaveCount(0)
  await Promise.all([
    apart.waitForEvent('close'),
    apart.getByTestId('thread').getByTestId('display-return').click(),
  ])
  await expect(panel.getByTestId('thread')).toContainText(`Groupe ${text}`)
})

test('a team, its private channel, a call to all and the activity feed', async ({
  browser,
}, info) => {
  test.setTimeout(180_000)
  const one = await person(browser, 'salarie')
  const other = await person(browser, 'commercial')
  const name = `Équipe ${info.project.name} ${Date.now()}`

  // Une personne sans fonction de direction crée une équipe ; l'autre la reçoit.
  await lists(one, 'teams')
  await one.getByTestId('new-team').click()
  const form = one.getByTestId('new-conversation')
  await form.locator('input[name=conversation-name]').fill(name)
  await addPeople(form, 'Nadège Mouele')
  await form.getByTestId('new-conversation-send').click()
  await expect(one.getByTestId('thread-title')).toContainText(name)

  // Le canal privé n'existe pas pour qui n'y est pas.
  await openTeam(one, name)
  await one.getByTestId('new-channel').click()
  await form.locator('input[name=conversation-name]').fill('Entre propriétaires')
  await form.getByTestId('channel-access').locator('input[value=private]').check()
  await form.getByTestId('new-conversation-send').click()
  await expect(one.getByTestId('private-notice')).toBeVisible()
  await openTeam(one, name)
  await expect(one.getByTestId('channel-row')).toHaveCount(2)
  await openTeam(other, name)
  await expect(other.getByTestId('channel-row')).toHaveCount(1)
  await other.screenshot({ path: `test-results/equipe-${info.project.name}.png` })

  // @canal : prévenue par l'activité, qui ramène au message.
  await lists(other, 'talks')
  await openChannel(one, name)
  await one.getByTestId('message-field').pressSequentially('@can')
  await one.getByTestId('mention-option').first().click()
  await one.getByTestId('message-field').pressSequentially('rendez-vous à 9 h')
  await one.getByTestId('message-send').click()
  await lists(other, 'activity')
  const news = other.getByTestId('activity').filter({ hasText: name })
  await expect(news.first()).toContainText('rendez-vous')
  await other.screenshot({ path: `test-results/activite-${info.project.name}.png` })
  await news.first().click()
  await expect(other.locator('.message.highlighted')).toContainText('rendez-vous')

  // Chercher une personne, puis lui écrire.
  await lists(other, 'talks')
  await other.getByTestId('message-search').fill('koumba')
  await other
    .getByTestId('person-found')
    .filter({ hasText: 'Yannick' })
    .getByTestId('person-write')
    .click()
  await expect(other.getByTestId('thread-title')).toContainText('Yannick Koumba')

  // Fermée : l'équipe se lit encore, sans zone de saisie.
  await openTeam(one, name)
  await one.getByTestId('open-team-settings').click()
  await one.getByTestId('team-close').click()
  await one.getByTestId('team-end-confirm').click()
  await expect(one.getByTestId('team-reopen')).toBeVisible()
})
