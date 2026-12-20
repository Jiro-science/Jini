// Coffre-fort (SPEC §6.F), API simulée : la finance ajoute un contrat avec le public proposé
// pour sa catégorie, complété d'une personne ; une pièce d'identité reste aux fondateurs ;
// l'échéance proche ressort en orange ; un lecteur sans droit d'ajout ne voit pas le formulaire.
// Les règles (public, versions, lien à usage unique, audit) sont vérifiées par test_vault.py.
import { expect, test, type Page, type Route } from '@playwright/test'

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
  await form.getByRole('combobox').first().selectOption('official_id')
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
