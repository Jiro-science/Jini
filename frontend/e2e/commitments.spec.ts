// Engagements récurrents (§6.D), API simulée : la finance crée un engagement et en change le
// statut avec un pourquoi ; le référent répond à « Toujours utile ? ». Les règles (qui gère,
// qui voit, génération des dépenses, montants datés) sont vérifiées par test_commitments.py.
import { expect, test, type Page, type Route } from '@playwright/test'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const RENT = {
  id: 'c-1',
  name: 'Loyer du bureau',
  kind: 'rent',
  referent: 'Eli Fictif',
  mine: false,
  department: 'Opérations',
  category: 'Loyer',
  rationale: "Bureau de l'équipe",
  periodicity: 'monthly',
  first_due_on: '2026-12-05',
  auto_renew: true,
  termination_deadline: '2026-12-31',
  reminder_days: 30,
  status: 'active',
  current_amount_xaf: '300000',
  next_due_on: '2026-12-05',
  next_amount_xaf: '300000',
  amounts: [
    {
      valid_from: '2026-12-05',
      amount_xaf: '300000',
      rationale: "Bureau de l'équipe",
      recorded_at: '2026-11-17T09:00:00Z',
      replaced: false,
    },
  ],
  outdated_expenses: [],
  renewal_deadline: null,
  can_answer: false,
}

async function mock(page: Page, commitments: unknown[], canManage: boolean) {
  const calls: { url: string; body: unknown }[] = []
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-17T17:00:00Z' }),
  )
  await page.route('**/api/commitments**', (route) => {
    if (route.request().method() === 'POST') {
      calls.push({ url: route.request().url(), body: route.request().postDataJSON() })
      return json(route, 200, {})
    }
    return json(route, 200, {
      commitments,
      can_manage: canManage,
      departments: canManage ? [{ id: 'd-1', name: 'Opérations' }] : [],
      categories: canManage ? [{ id: 'k-1', name: 'Loyer' }] : [],
      people: canManage ? [{ id: 'u-1', name: 'Eli Fictif' }] : [],
    })
  })
  return calls
}

test('finance creates a commitment and suspends one with a reason', async ({ page }) => {
  const calls = await mock(page, [RENT], true)
  await page.goto('/engagements')
  await expect(page.getByTestId('commitment')).toHaveCount(1)
  await page.getByTestId('commitment-new').click()
  const form = page.getByTestId('commitment-create')
  await form.locator('input[name=name]').fill('Hébergement des serveurs')
  await form.locator('select[name=kind]').selectOption('hosting')
  await form.locator('input[name=amount]').fill('45 000')
  await form.locator('input[name=first_due_on]').fill('2026-12-01')
  await form.locator('input[name=rationale]').fill('Serveurs de TaxiPay')
  await page.getByTestId('commitment-create-submit').click()
  await expect.poll(() => calls.length).toBe(1)
  expect(calls[0]?.body).toMatchObject({
    name: 'Hébergement des serveurs',
    kind: 'hosting',
    amount: '45000',
    referent_id: 'u-1',
    department_id: 'd-1',
    category_id: 'k-1',
    termination_deadline: null,
    reminder_days: 30,
  })
  await page.getByTestId('commitment').getByRole('button').click()
  await page.getByTestId('commitment-suspend').click()
  await page.locator('input[name=reason]').fill('Bureau fermé en décembre')
  await page.getByTestId('commitment-confirm').click()
  await expect.poll(() => calls.at(-1)?.url).toContain('/api/commitments/c-1/status')
  expect(calls.at(-1)?.body).toEqual({ action: 'suspend', reason: 'Bureau fermé en décembre' })
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow).toBeLessThanOrEqual(0)
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/commitments-${test.info().project.name}.png`,
      fullPage: true,
    })
})

test('the referent answers still useful, without management buttons', async ({ page }) => {
  const calls = await mock(
    page,
    [{ ...RENT, mine: true, renewal_deadline: '2026-12-31', can_answer: true }],
    false,
  )
  await page.goto('/engagements')
  await expect(page.getByText('Toujours utile ?')).toBeVisible()
  await page.getByTestId('commitment').getByRole('button').click()
  await expect(page.getByTestId('commitment-renewal')).toBeVisible()
  await expect(page.getByTestId('commitment-suspend')).toHaveCount(0)
  await expect(page.getByTestId('commitment-create')).toHaveCount(0)
  await page.getByTestId('commitment-renewal-no').click()
  await page.locator('input[name=reason]').fill('Nous changeons de bureau')
  await page.getByTestId('commitment-confirm').click()
  await expect.poll(() => calls.at(-1)?.url).toContain('/api/commitments/c-1/renewal')
  expect(calls.at(-1)?.body).toEqual({ answer: 'no', reason: 'Nous changeons de bureau' })
})

test('a correction says what it replaces, and flags the expense already created', async ({
  page,
}) => {
  const corrected = {
    ...RENT,
    id: 'c-2',
    name: 'Internet',
    current_amount_xaf: null,
    next_amount_xaf: '350000',
    amounts: [
      { ...RENT.amounts[0], replaced: true },
      {
        ...RENT.amounts[0],
        amount_xaf: '350000',
        rationale: 'Erreur de saisie',
        recorded_at: '2026-11-18T09:00:00Z',
      },
    ],
    outdated_expenses: [
      {
        due_on: '2026-12-05',
        amount_xaf: '300000',
        expected_xaf: '350000',
        paid: false,
        correcting: false,
      },
    ],
  }
  const calls = await mock(page, [RENT, corrected], true)
  await page.goto('/engagements')
  const rows = page.getByTestId('commitment')
  // Avant la première échéance, le montant prévu se lit déjà.
  await expect(rows.nth(1)).toContainText(/350\s000/)
  await rows.nth(1).getByRole('button').click()
  await expect(page.getByTestId('commitment-outdated')).toContainText(/300\s000.*350\s000/)
  await page.getByTestId('commitment-history').locator('summary').click()
  await expect(page.getByTestId('commitment-history').locator('li')).toHaveCount(2)
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/commitment-outdated-${test.info().project.name}.png`,
    })
  await page.getByTestId('dialog-close').click()

  await rows.nth(0).getByRole('button').click()
  await expect(page.getByTestId('commitment-outdated')).toHaveCount(0)
  await page.getByTestId('commitment-amount').click()
  await page.locator('input[name=amount]').fill('360 000')
  await page.locator('input[name=valid_from]').fill('2027-01-05')
  await expect(page.getByTestId('commitment-replaces')).toHaveCount(0)
  await page.locator('input[name=valid_from]').fill('2026-12-05')
  await expect(page.getByTestId('commitment-replaces')).toContainText(/300\s000/)
  await page.locator('input[name=reason]').fill('Erreur de saisie')
  await page.getByTestId('commitment-amount-confirm').click()
  await expect.poll(() => calls.at(-1)?.url).toContain('/api/commitments/c-1/amounts')
  expect(calls.at(-1)?.body).toEqual({
    amount: '360000',
    valid_from: '2026-12-05',
    rationale: 'Erreur de saisie',
  })
})
