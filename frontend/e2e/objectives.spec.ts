// Objectifs (SPEC §6.G), API simulée : la direction crée un objectif avec ses déclinaisons ; un
// membre du pôle concerné fait avancer le statut. Les règles (confidentialité, droits, abandon
// motivé, avancement) sont vérifiées par test_objectives.py.
import { expect, test, type Page, type Route } from '@playwright/test'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const OBJECTIVE = {
  id: 'o-1',
  title: 'Lancer le paiement mobile',
  details: true,
  rationale: 'Toucher les chauffeurs sans banque',
  confidentiality: 'all',
  owner: 'Eli Fictif',
  departments: ['Opérations'],
  status: 'in_progress',
  priority: 'high',
  progress: '50',
  items: [
    { id: 'i-1', title: "Choisir l'agrégateur", status: 'achieved' },
    { id: 'i-2', title: 'Tester avec dix chauffeurs', status: 'to_do' },
  ],
  history: [],
  can_edit: true,
}

async function mock(page: Page, objectives: unknown[], canCreate: boolean) {
  const calls: { url: string; body: unknown }[] = []
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-17T17:00:00Z' }),
  )
  await page.route('**/api/objectives**', (route) => {
    if (route.request().method() === 'POST') {
      calls.push({ url: route.request().url(), body: route.request().postDataJSON() })
      return json(route, 200, OBJECTIVE)
    }
    return json(route, 200, {
      objectives,
      can_create: canCreate,
      departments: canCreate ? [{ id: 'd-1', name: 'Opérations' }] : [],
      people: [],
    })
  })
  return calls
}

test('management creates an objective; a member moves it forward', async ({ page }) => {
  const calls = await mock(page, [OBJECTIVE], true)
  await page.goto('/objectifs')
  await expect(page.getByTestId('objective-progress')).toHaveText('50 %')
  await page.getByTestId('objective-new').click()
  const form = page.getByTestId('objective-create')
  await form.locator('input[name=title]').fill('Ouvrir Port-Gentil')
  await form.locator('input[name=rationale]').fill('Deuxième ville du pays')
  await page.getByTestId('objective-steps').click()
  await form.locator('textarea[name=items]').fill('Recruter un responsable\nTrouver un local')
  await page.getByTestId('objective-create-submit').click()
  await expect.poll(() => calls.length).toBe(1)
  expect(calls[0]?.body).toMatchObject({
    title: 'Ouvrir Port-Gentil',
    items: ['Recruter un responsable', 'Trouver un local'],
  })
  await page.getByTestId('objective').getByRole('button').click()
  await page.getByTestId('objective-item-done').click()
  await expect.poll(() => calls.at(-1)?.url).toContain('/api/objectives/items/i-2/status')
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow).toBeLessThanOrEqual(0)
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/objectives-${test.info().project.name}.png`,
      fullPage: true,
    })
})

test('a reader sees the global objective, not its details', async ({ page }) => {
  await mock(
    page,
    [{ ...OBJECTIVE, can_edit: false, details: false, rationale: null, items: [], history: [] }],
    false,
  )
  await page.goto('/objectifs')
  await expect(page.getByTestId('objective')).toHaveCount(1)
  await expect(page.getByTestId('objective-progress')).toHaveText('50 %')
  await expect(page.getByRole('progressbar').first()).toHaveAttribute('aria-valuenow', '50')
  await page.getByTestId('objective').getByRole('button').click()
  await expect(page.getByTestId('objective-sheet')).toBeVisible()
  await expect(page.getByTestId('objective-item')).toHaveCount(0)
  await expect(page.getByText('Toucher les chauffeurs')).toHaveCount(0)
  await expect(page.getByTestId('objective-edit')).toHaveCount(0)
  await expect(page.getByTestId('objective-create')).toHaveCount(0)
})
