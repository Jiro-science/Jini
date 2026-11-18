// Coffre-fort (SPEC §6.F), API simulée : la finance ajoute un document (fichier téléversé puis
// rangé), l'échéance proche ressort en orange ; une pièce d'identité part au niveau fondateurs ;
// un lecteur sans droit d'ajout ne voit pas le formulaire. Les règles (niveaux, versions, lien
// à usage unique, audit) sont vérifiées par test_vault.py.
import { expect, test, type Page, type Route } from '@playwright/test'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const DOCUMENT = {
  id: 'v-1',
  title: 'Assurance flotte',
  category: 'insurance',
  confidentiality: 'all',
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
      documents: [DOCUMENT],
      can_add: canAdd,
      levels: canAdd ? ['all', 'management_and_shareholders', 'management'] : [],
      categories: canAdd ? ['statutes', 'insurance', 'official_id'] : [],
      alert_days: 30,
    })
  })
  return added
}

test('finance files an identity document at the founders level', async ({ page }) => {
  const added = await mock(page, true)
  await page.goto('/coffre-fort')
  await expect(page.getByTestId('vault-expiry')).toHaveClass(/attente/)
  const form = page.getByTestId('vault-add')
  await form.locator('input[name=title]').fill('Pièce du gérant')
  await form.getByRole('combobox').first().selectOption('official_id')
  await expect(form.locator('select[name=confidentiality]')).toHaveCount(0)
  await page.getByTestId('vault-file').setInputFiles({
    name: 'piece.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from('%PDF-1.4'),
  })
  await page.getByTestId('vault-add-submit').click()
  await expect.poll(() => added.length).toBe(1)
  expect(added[0]).toMatchObject({
    title: 'Pièce du gérant',
    category: 'official_id',
    confidentiality: 'founders',
    file_id: 'f-1',
  })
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

test('a reader sees the documents but not the form', async ({ page }) => {
  await mock(page, false)
  await page.goto('/coffre-fort')
  await expect(page.getByTestId('vault-document')).toHaveCount(1)
  await expect(page.getByTestId('vault-add')).toHaveCount(0)
})
