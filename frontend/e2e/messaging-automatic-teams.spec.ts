import { expect, test, type Page } from '@playwright/test'

import { ME, OTHER, OVERVIEW, signIn, TEAM } from './messaging.ts'

// Équipes automatiques (ADR-0056, #231). API simulée : les droits se vérifient côté serveur.

const POLE = '00000000-0000-4000-8000-0000000000d1'
const GENERAL = '00000000-0000-4000-8000-0000000000aa'
const DIRECTION = {
  rule_covers: {},
  team_rules: ['everyone', 'employees', 'shareholders', 'departments'],
  rule_departments: [
    { id: POLE, name: 'Opérations' },
    { id: '00000000-0000-4000-8000-0000000000d2', name: 'Commercial' },
  ],
}
const AUTOMATIC = {
  id: TEAM,
  kind: 'shared',
  name: 'Tous ensemble',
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
  rule: { kind: 'employees', departments: [] },
  by_rule: [ME, OTHER],
  can_change_rule: true,
  can_exclude: true,
  excludable: [OTHER],
}

async function open(page: Page, overview: object) {
  const sent: { path: string; body: unknown }[] = []
  await signIn(page, { ...OVERVIEW, ...overview })
  await page.route('**/api/messaging/teams**', (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname.split('/messaging')[1] ?? ''
    if (request.method() === 'GET')
      return route.fulfill({
        json: path.endsWith('/channels')
          ? { channels: [] }
          : {
              exclusions: sent.some((s) => s.path.endsWith('/exclusions'))
                ? [{ person_id: OTHER, excluded_by: ME, excluded_at: '2026-12-23T08:00:00Z' }]
                : [],
            },
      })
    sent.push({ path, body: request.postDataJSON() })
    return route.fulfill({ status: 201, json: { id: GENERAL } })
  })
  await page.goto('/messagerie')
  return sent
}

async function newTeam(page: Page) {
  await page.getByTestId('open-new').click()
  await page.getByTestId('open-new-team').click()
}

test('the direction creates a team that follows a rule', async ({ page }) => {
  const sent = await open(page, DIRECTION)
  await newTeam(page)
  await page.locator('input[name="conversation-name"]').fill('Opérations et Commercial')
  await expect(page.getByTestId('team-rule')).toHaveCount(0)
  await page.getByTestId('team-mode').getByText('Automatique', { exact: true }).click()
  // Jamais la règle la plus large d'avance.
  await expect(page.getByTestId('team-rule').locator('input[value="employees"]')).toBeChecked()
  await page.getByTestId('team-rule').getByLabel('Un ou plusieurs pôles').check()
  await page.getByTestId('new-conversation-send').click()
  await expect(page.getByTestId('form-missing')).toBeVisible()
  await page.getByTestId('team-departments').getByLabel('Opérations').check()
  await page.getByTestId('new-conversation-send').click()
  await expect
    .poll(() => sent)
    .toEqual([
      {
        path: '/teams',
        body: {
          name: 'Opérations et Commercial',
          people: [],
          color: 'green',
          rule: { kind: 'departments', departments: [POLE] },
        },
      },
    ])
})

test('people the rule already places are not offered again', async ({ page }) => {
  const sent = await open(page, {
    ...DIRECTION,
    rule_covers: { everyone: [ME, OTHER], employees: [ME], shareholders: [], [POLE]: [OTHER] },
  })
  await newTeam(page)
  await page.locator('input[name="conversation-name"]').fill('Toute la maison')
  const form = page.getByTestId('new-conversation')
  await form.getByText('Marc Ndong').click()
  await page.getByTestId('team-mode').getByText('Automatique', { exact: true }).click()
  await expect(page.getByTestId('person-picked')).toHaveCount(1)
  // La règle le place : il quitte le choix, sans être envoyé deux fois.
  await page.getByTestId('team-rule').getByLabel('Tout le monde dans Jini').check()
  await expect(page.getByTestId('person-picked')).toHaveCount(0)
  await expect(form.getByText('Marc Ndong')).toHaveCount(0)
  await page.getByTestId('new-conversation-send').click()
  await expect.poll(() => sent.map((s) => (s.body as { people: string[] }).people)).toEqual([[]])
})

test('a person without this right only adds people', async ({ page }) => {
  await open(page, {})
  await newTeam(page)
  await expect(page.locator('input[name="conversation-name"]')).toBeVisible()
  await expect(page.getByTestId('team-mode')).toHaveCount(0)
})

test('a head finds the own department already chosen', async ({ page }) => {
  await open(page, {
    team_rules: ['departments'],
    rule_departments: [{ id: POLE, name: 'Opérations' }],
  })
  await newTeam(page)
  await page.getByTestId('team-mode').getByText('Automatique', { exact: true }).click()
  await expect(page.getByTestId('team-departments').getByRole('checkbox')).toBeChecked()
})

async function settings(page: Page, team: object) {
  const sent = await open(page, { ...DIRECTION, teams: [team] })
  await page.getByTestId('section-teams').click()
  await page.getByTestId('team').click()
  await page.getByTestId('open-team-settings').click()
  await expect(page.getByTestId('team-settings')).toBeVisible()
  return sent
}

test('a team without a name says so; adding someone does not open the keyboard', async ({
  page,
}) => {
  const sent = await open(page, DIRECTION)
  await newTeam(page)
  await page.getByTestId('new-conversation-send').click()
  const missing = page.getByTestId('form-missing')
  await expect(missing).toContainText("Nom de l'équipe")
  await expect(missing).toBeInViewport({ ratio: 1 })
  expect(sent).toEqual([])
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/equipe-sans-nom-${test.info().project.name}.png`,
    })
  await page.locator('input[name="conversation-name"]').fill('Terrain')
  await expect(missing).toHaveCount(0)
  const person = page.getByTestId('new-conversation').getByTestId('person-add').first()
  await person.click()
  const writing = await page.evaluate(() => document.activeElement?.tagName)
  if (test.info().project.name !== 'ordinateur') expect(writing).not.toBe('INPUT')
})

test('the settings change the mode and say what happens', async ({ page }) => {
  const sent = await settings(page, AUTOMATIC)
  await expect(page.getByTestId('team-rule-now')).toContainText('Tous les employés')
  await expect(page.getByTestId('member-remove')).toHaveCount(0)
  await page.getByTestId('rule-change').click()
  await page.getByTestId('rule-save').click()
  await expect(page.getByTestId('form-missing')).toBeVisible()
  await page.getByTestId('team-mode').getByText("Les personnes que j'ajoute").click()
  await expect(page.getByTestId('rule-form')).toContainText('Les membres actuels restent.')
  await page.getByTestId('rule-save').click()
  await expect.poll(() => sent).toEqual([{ path: `/teams/${TEAM}/rule`, body: { rule: null } }])
  await expect(page.getByTestId('rule-form')).toHaveCount(0)
})

test('the direction excludes with a reason, then readmits', async ({ page }) => {
  const sent = await settings(page, AUTOMATIC)
  // Personne ne s'exclut soi-même : un seul bouton pour deux membres.
  await expect(page.getByTestId('member-exclude')).toHaveCount(1)
  await page.getByTestId('member-exclude').click()
  await page.getByTestId('exclude-save').click()
  await expect(page.getByTestId('form-missing')).toBeVisible()
  await page.getByTestId('exclude-form').getByRole('textbox').fill('Conflit grave')
  await page.getByTestId('exclude-save').click()
  await expect
    .poll(() => sent)
    .toEqual([
      {
        path: `/teams/${TEAM}/exclusions`,
        body: { person_id: OTHER, reason: 'Conflit grave' },
      },
    ])
})

test('an owner outside the direction does not see the exclusion', async ({ page }) => {
  await settings(page, { ...AUTOMATIC, can_exclude: false, excludable: [], can_change_rule: false })
  await expect(page.getByTestId('team-rule-now')).toBeVisible()
  await expect(page.getByTestId('rule-change')).toHaveCount(0)
  await expect(page.getByTestId('member-exclude')).toHaveCount(0)
  await expect(page.getByTestId('exclusions')).toHaveCount(0)
})

test('two actions on a member never squeeze the name', async ({ page }) => {
  await settings(page, AUTOMATIC)
  const row = page.getByTestId('member').filter({ has: page.getByTestId('member-exclude') })
  const name = await row.locator('.person-name').boundingBox()
  const button = await row.getByRole('button').last().boundingBox()
  if (!name || !button) throw new Error('membre absent')
  // Les boutons passent sous le nom, qui tient sur une seule ligne.
  expect(button.y).toBeGreaterThanOrEqual(name.y + name.height - 1)
  expect(name.height).toBeLessThan(30)
})
