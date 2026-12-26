// Patrimoine (SPEC §6.E), API simulée : la finance enregistre un achat (sa dépense part dans le
// circuit), change l'état d'un bien avec un pourquoi ; un employé voit son bien sans le gérer.
// Les règles (réglage du Président, RG-14, statut, périmètre) sont vérifiées par test_assets.py.
import { expect, test, type Page, type Route } from '@playwright/test'

import { choose } from './forms.ts'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const LAPTOP = {
  id: 'a-1',
  name: 'Ordinateur portable',
  category: 'Informatique',
  department: 'Opérations',
  origin: 'purchase',
  value_xaf: '450000',
  acquired_on: '2026-11-10',
  rationale: 'Poste du support',
  state: 'new',
  assignee: 'Eli Fictif',
  mine: false,
  status: 'pending',
  files: 0,
  can_manage: true,
  can_confirm: false,
}

async function mock(page: Page, assets: unknown[], canDeclare: boolean) {
  const calls: { url: string; body: unknown }[] = []
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-17T17:00:00Z' }),
  )
  await page.route('**/api/assets**', (route) => {
    if (route.request().method() === 'POST') {
      calls.push({ url: route.request().url(), body: route.request().postDataJSON() })
      return json(route, 201, { id: 'a-2', status: 'pending', expense_id: 'e-1' })
    }
    return json(route, 200, {
      assets,
      mode: 'finance_president',
      can_declare: canDeclare,
      departments: canDeclare ? [{ id: 'd-1', name: 'Opérations' }] : [],
      people: canDeclare ? [{ id: 'u-1', name: 'Eli Fictif' }] : [],
      expense_categories: canDeclare ? [{ id: 'k-1', name: 'Matériel' }] : [],
      in_kind_movements: [],
    })
  })
  return calls
}

test('finance records a purchase and puts an asset out of service', async ({ page }) => {
  const calls = await mock(page, [LAPTOP], true)
  await page.goto('/patrimoine')
  await expect(page.getByTestId('asset-status')).toHaveText('En attente')
  await page.getByTestId('asset-new').click()
  const form = page.getByTestId('asset-declare')
  // Pas de bien plus ancien que l'entreprise (ADR-0057).
  await expect(form.locator('input[name=acquired_on]')).toHaveAttribute('min', '2025-01-01')
  await form.locator('input[name=name]').fill('Écran 27 pouces')
  await form.locator('input[name=category]').fill('Informatique')
  await form.locator('input[name=amount]').fill('150 000')
  await form.locator('input[name=rationale]').fill('Second écran pour le design')
  await page.getByTestId('asset-declare-submit').click()
  await expect.poll(() => calls.length).toBe(1)
  expect(calls[0]?.body).toMatchObject({
    name: 'Écran 27 pouces',
    origin: 'purchase',
    department_id: 'd-1',
    amount: '150000',
    expense_category_id: 'k-1',
    paid_by: 'company',
  })
  await page.getByTestId('asset').getByRole('button').click()
  await page.getByTestId('asset-state').click()
  // Même état : rien à enregistrer.
  await page.getByTestId('asset-state-submit').click()
  await expect(page.getByTestId('form-missing')).toBeVisible()
  await choose(page, 'state', 'out_of_service')
  await page.locator('input[name=reason]').fill('Écran cassé')
  await page.getByTestId('asset-state-submit').click()
  await expect.poll(() => calls.at(-1)?.url).toContain('/api/assets/a-1/state')
  expect(calls.at(-1)?.body).toEqual({ state: 'out_of_service', reason: 'Écran cassé' })
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow).toBeLessThanOrEqual(0)
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/assets-${test.info().project.name}.png`,
      fullPage: true,
    })
})

test('an employee sees the asset attributed to them, without managing it', async ({ page }) => {
  await mock(
    page,
    [{ ...LAPTOP, status: 'confirmed', mine: true, can_manage: false, assignee: 'Moi' }],
    false,
  )
  await page.goto('/patrimoine')
  await expect(page.getByTestId('asset-status')).toHaveText('Confirmé')
  await page.getByTestId('asset').getByRole('button').click()
  await expect(page.getByTestId('asset-sheet')).toContainText('Vous')
  await expect(page.getByTestId('asset-state')).toHaveCount(0)
  await expect(page.getByTestId('receipt-add')).toHaveCount(0)
  await expect(page.getByTestId('asset-declare')).toHaveCount(0)
})
