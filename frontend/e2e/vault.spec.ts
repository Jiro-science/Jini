// Coffre-fort (SPEC §6.F), API simulée : la finance ajoute un contrat avec le public proposé
// pour sa catégorie, complété d'une personne ; une pièce d'identité reste aux fondateurs ;
// l'échéance proche ressort en orange ; un lecteur sans droit d'ajout ne voit pas le formulaire.
// Les règles (public, versions, lien à usage unique, audit) sont vérifiées par test_vault.py.
import { expect, test, type Page, type Route } from '@playwright/test'

import { choose } from './forms.ts'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const DOCUMENT = {
  id: 'v-1',
  title: 'Assurance flotte',
  category: 'insurance',
  audience: { roles: ['all'], departments: [], people: [] },
  confidentiality: 'audience',
  concerns: null,
  sensitive: false,
  expires_on: '2026-12-01',
  expiry: 'expiring',
  note: null,
  added_at: '2026-11-18T10:00:00Z',
  previous: [],
  readings: [],
  my_reading: null,
  can_request_reading: false,
}

async function mock(page: Page, canAdd: boolean) {
  const added: unknown[] = []
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-18T17:00:00Z' }),
  )
  await page.route('**/api/files', (route) =>
    json(route, 201, {
      id: 'f-1',
      name: 'piece.pdf',
      kind: 'pdf',
      size_bytes: 10,
      uploaded_at: '2026-11-18T10:00:00Z',
    }),
  )
  await page.route('**/api/vault**', (route) => {
    if (route.request().method() === 'POST') {
      added.push(route.request().postDataJSON())
      return json(route, 201, DOCUMENT)
    }
    return json(route, 200, {
      documents: [canAdd ? DOCUMENT : { ...DOCUMENT, audience: null }],
      can_add: canAdd,
      categories: canAdd ? ['contract', 'insurance', 'official_id'] : [],
      roles: canAdd ? ['all', 'employee', 'president', 'finance', 'founder'] : [],
      departments: canAdd ? [{ id: 'd-1', name: 'Opérations' }] : [],
      people: canAdd ? [{ id: 'u-1', name: 'Eli Fictif' }] : [],
      suggested: canAdd ? { contract: ['president', 'finance'], insurance: ['all'] } : {},
      sensitive_by_default: canAdd ? ['contract', 'official_id'] : [],
      alert_days: 30,
    })
  })
  return added
}

async function attach(page: Page) {
  await page.getByTestId('vault-file').setInputFiles({
    name: 'piece.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from('%PDF-1.4'),
  })
}

test('finance files a contract for the suggested people plus one person', async ({ page }) => {
  const added = await mock(page, true)
  await page.goto('/coffre-fort')
  await expect(page.getByTestId('vault-expiry')).toHaveClass(/attente/)
  await page.getByTestId('vault-document').getByRole('button').click()
  await expect(page.getByTestId('vault-audience')).toContainText('Tout le monde')
  await page.getByTestId('dialog-close').click()
  await page.getByTestId('vault-new').click()
  const form = page.getByTestId('vault-add')
  await form.locator('input[name=title]').fill('Contrat du chauffeur')
  // Public proposé pour un contrat : Président et finance, déjà cochés.
  const audience = page.getByTestId('vault-audience-form')
  await expect(audience.getByLabel('Président')).toBeChecked()
  await audience.getByText('Des personnes').click()
  await audience.getByLabel('Eli Fictif').check()
  await attach(page)
  await page.getByTestId('vault-add-submit').click()
  await expect.poll(() => added.length).toBe(1)
  expect(added[0]).toMatchObject({
    title: 'Contrat du chauffeur',
    category: 'contract',
    roles: ['president', 'finance'],
    person_ids: ['u-1'],
    sensitive: true,
    file_id: 'f-1',
  })
  // Sensible : « Tout le monde » et « Employés » ne sont pas proposés.
  await expect(page.getByTestId('vault-audience-form').getByLabel('Tout le monde')).toHaveCount(0)
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow).toBeLessThanOrEqual(0)
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/vault-${test.info().project.name}.png`,
      fullPage: true,
    })
})

test('an identity document concerns one person, never everyone', async ({ page }) => {
  const added = await mock(page, true)
  await page.goto('/coffre-fort')
  await page.getByTestId('vault-new').click()
  const form = page.getByTestId('vault-add')
  await form.locator('input[name=title]').fill('Pièce du gérant')
  await choose(form, 'category', 'official_id')
  await page.getByTestId('vault-concerns').selectOption('u-1')
  await expect(page.getByTestId('vault-sensitive')).toHaveCount(0) // toujours sensible
  await expect(page.getByTestId('vault-audience-form').getByLabel('Tout le monde')).toHaveCount(0)
  await attach(page)
  await page.getByTestId('vault-add-submit').click()
  await expect.poll(() => added.length).toBe(1)
  expect(added[0]).toMatchObject({
    category: 'official_id',
    concerns_user_id: 'u-1',
    sensitive: true,
  })
})

test('a reader sees the documents but not the form', async ({ page }) => {
  await mock(page, false)
  await page.goto('/coffre-fort')
  await expect(page.getByTestId('vault-document')).toHaveCount(1)
  await expect(page.getByTestId('vault-add')).toHaveCount(0)
  await page.getByTestId('vault-document').getByRole('button').click()
  await expect(page.getByTestId('vault-open')).toBeVisible()
  await expect(page.getByTestId('vault-audience')).toHaveCount(0)
})

// Tâches de lecture (#169) : le Président demande de lire une procédure à une personne qui la
// voit déjà ; la personne visée confirme « J'ai lu » ; le demandeur voit qui a lu.
test('the president asks for a reading and sees who has read', async ({ page }) => {
  const sent: unknown[] = []
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-18T17:00:00Z' }),
  )
  await page.route('**/api/vault/v-1/readers', (route) =>
    json(route, 200, { people: [{ id: 'u-1', name: 'Eli Fictif' }] }),
  )
  await page.route('**/api/vault/v-1/readings', (route) => {
    sent.push(route.request().postDataJSON())
    return json(route, 201, {})
  })
  let asked = false
  await page.route('**/api/vault', (route) => {
    asked = asked || sent.length > 0
    const doc = {
      ...DOCUMENT,
      can_request_reading: true,
      readings: asked
        ? [
            {
              id: 'r-1',
              kind: 'procedure',
              due_on: '2026-11-25',
              message: null,
              requested_at: '2026-11-18T10:00:00Z',
              people: [
                { name: 'Eli Fictif', read_at: null },
                { name: 'Ana Fictive', read_at: '2026-11-19T08:00:00Z' },
              ],
            },
          ]
        : [],
    }
    return json(route, 200, { ...EMPTY_VIEW, documents: [doc] })
  })
  await page.goto('/coffre-fort')
  await page.getByTestId('vault-document').getByRole('button').click()
  await page.getByTestId('vault-ask').click()
  await page.getByTestId('vault-ask-send').click()
  await expect(page.getByTestId('form-missing')).toBeVisible()
  await page.getByTestId('vault-ask-person').check()
  await page.getByTestId('vault-ask-send').click()
  await expect(page.getByTestId('vault-reader').first()).toContainText('pas encore lu')
  await expect(page.getByTestId('vault-reader').last()).toContainText('lu le 19')
  expect(sent).toEqual([
    expect.objectContaining({ kind: 'procedure', person_ids: ['u-1'], message: null }),
  ])
})

test('the person asked confirms the reading', async ({ page }) => {
  let read = false
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-18T17:00:00Z' }),
  )
  await page.route('**/api/vault/readings/r-1/read', (route) => {
    read = true
    return json(route, 200, { read_at: '2026-11-19T08:00:00Z' })
  })
  await page.route('**/api/vault', (route) => {
    const mine = read
      ? null
      : {
          id: 'r-1',
          kind: 'procedure',
          due_on: '2026-11-25',
          message: 'Avant lundi',
          requested_by: 'Pia Fictive',
        }
    return json(route, 200, { ...EMPTY_VIEW, documents: [{ ...DOCUMENT, my_reading: mine }] })
  })
  await page.goto('/coffre-fort')
  await page.getByTestId('vault-document').getByRole('button').click()
  await expect(page.getByTestId('vault-my-reading')).toContainText('Pia Fictive')
  await page.getByTestId('vault-read').click()
  await expect(page.getByTestId('vault-my-reading')).toHaveCount(0)
  expect(read).toBe(true)
})

const EMPTY_VIEW = {
  can_add: false,
  categories: [],
  roles: [],
  departments: [],
  people: [],
  suggested: {},
  sensitive_by_default: [],
  alert_days: 30,
}

test('chips and search narrow the list, with their count', async ({ page }) => {
  await mock(page, false)
  await page.route('**/api/vault', (route) =>
    json(route, 200, {
      documents: [
        { ...DOCUMENT, audience: null },
        { ...DOCUMENT, id: 'v-2', title: 'Bail du dépôt', category: 'contract', expiry: 'ok' },
        { ...DOCUMENT, id: 'v-3', title: 'Contrat du garage', category: 'contract', expiry: 'ok' },
      ],
      can_add: false,
      categories: [],
      roles: [],
      departments: [],
      people: [],
      suggested: {},
      sensitive_by_default: [],
      alert_days: 30,
    }),
  )
  await page.goto('/coffre-fort')
  const lines = page.getByTestId('vault-document')
  await expect(lines).toHaveCount(3)
  const contracts = page.getByTestId('vault-filters-contract')
  await expect(contracts).toContainText('2')
  await contracts.click()
  await expect(contracts).toHaveAttribute('aria-pressed', 'true')
  await expect(lines).toHaveCount(2)
  await page.getByTestId('vault-filters-search').fill('depot')
  await expect(lines).toHaveText(/Bail du dépôt/)
})
