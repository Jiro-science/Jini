// Dépenses (§6.C, §5.3), API simulée : saisie sur téléphone avec photo du justificatif, puis
// validation et refus motivé par le valideur attendu. Le circuit réel (qui valide, périmètre,
// chaîne) est vérifié par test_expenses.py et test_policies_expenses.py.
import { expect, test, type Page, type Route } from '@playwright/test'

import { choose, chooseDay, nextStep } from './forms.ts'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const EXPENSE = {
  id: 'e-1',
  department: 'Opérations',
  category: 'Transport',
  amount_original: '25000.00',
  currency: 'XAF',
  amount_xaf: '25000',
  initial_xaf: null as string | null,
  spent_on: '2026-11-10',
  due_on: null,
  description: 'Taxi pour le rendez-vous client',
  rationale: 'Rendez-vous chez le partenaire',
  paid_by: 'employee',
  author: 'Eli Employé',
  mine: false,
  submitted_at: '2026-11-10T09:00:00Z',
  status: 'submitted',
  files: 1,
  rejection_reason: null,
  can_decide: true,
  payment_status: null,
  paid_on: null,
  cancel_reason: null,
  can_withdraw: false,
  can_settle: false,
  corrections: [] as object[],
  can_correct: false,
}

function view(expenses: unknown[]) {
  return {
    expenses,
    categories: [{ id: 'c-1', name: 'Transport' }],
    departments: [{ id: 'd-1', name: 'Opérations' }],
    can_manage_categories: false,
  }
}

async function mock(page: Page, expenses: unknown[] = []) {
  const calls: { url: string; body: unknown }[] = []
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-17T17:00:00Z' }),
  )
  await page.route('**/api/files', (route) =>
    json(route, 201, {
      id: 'f-1',
      name: 'recu.jpg',
      kind: 'jpg',
      size_bytes: 3,
      uploaded_at: '2026-11-10T09:00:00Z',
    }),
  )
  await page.route('**/api/expenses**', (route) => {
    if (route.request().method() === 'POST') {
      calls.push({ url: route.request().url(), body: route.request().postDataJSON() })
      return json(route, 201, {})
    }
    return json(route, 200, view(expenses))
  })
  return calls
}

test('an employee submits an expense with a photo of the receipt', async ({ page }) => {
  const calls = await mock(page)
  await page.goto('/expenses')
  await page.getByTestId('expense-new').click()
  await page.getByTestId('start-paid').click()
  const form = page.getByTestId('expense-submit')
  await form.locator('input[name=amount]').fill('25 000')
  await page.getByTestId('expense-files').setInputFiles({
    name: 'recu.jpg',
    mimeType: 'image/jpeg',
    buffer: Buffer.from([0xff, 0xd8, 0xff]),
  })
  await nextStep(page)
  await form.locator('input[name=description]').fill('Taxi pour le rendez-vous client')
  await form.locator('input[name=rationale]').fill('Rendez-vous chez le partenaire')
  await choose(form, 'paid_by', 'employee')
  await nextStep(page)
  await form.getByRole('button', { name: 'Enregistrer' }).click()
  await expect.poll(() => calls.length).toBe(1)
  expect(calls[0]?.body).toMatchObject({
    amount: '25000',
    currency: 'XAF',
    department_id: 'd-1',
    category_id: 'c-1',
    paid_by: 'employee',
    file_ids: ['f-1'],
  })
  // La fenêtre se ferme, et un message le dit, au-dessus de la barre du bas.
  await expect(form).toBeHidden()
  const toast = page.getByTestId('toast')
  await expect(toast).toBeInViewport({ ratio: 1 })
  if (process.env.JINI_SCREENSHOTS) {
    await page.waitForTimeout(400)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/confirmation-${test.info().project.name}.png`,
    })
  }
  const bar = page.locator('.bottom-bar').filter({ visible: true })
  if ((await bar.count()) > 0) {
    const [low, high] = [await bar.boundingBox(), await toast.boundingBox()]
    expect((high?.y ?? 0) + (high?.height ?? 0)).toBeLessThanOrEqual(low?.y ?? 0)
  }
  await toast.getByRole('button').click()
  await expect(toast).toHaveCount(0)
})

test('the confirmation leaves by itself', async ({ page }) => {
  await mock(page)
  await page.goto('/expenses')
  await page.getByTestId('expense-new').click()
  await page.getByTestId('start-paid').click()
  await page.locator('input[name=amount]').fill('25 000')
  await nextStep(page)
  await page.locator('input[name=description]').fill('Taxi')
  await page.locator('input[name=rationale]').fill('Rendez-vous')
  await nextStep(page)
  await page.getByTestId('expense-submit').getByRole('button', { name: 'Enregistrer' }).click()
  await expect(page.getByTestId('toast')).toBeVisible()
  await expect(page.getByTestId('toast')).toHaveCount(0, { timeout: 8_000 })
})

test('what is missing is said next to the button', async ({ page }) => {
  const calls = await mock(page)
  await page.goto('/expenses')
  await page.getByTestId('expense-new').click()
  await page.getByTestId('start-paid').click()
  const form = page.getByTestId('expense-submit')
  await expect(form.locator('input[name=amount]')).toBeVisible()
  const phone = (page.viewportSize()?.width ?? 1280) < 720
  if (phone) await page.getByTestId('step-next').click()
  else await form.getByRole('button', { name: 'Enregistrer' }).click()
  const missing = page.getByTestId('form-missing')
  await expect(missing).toContainText(phone ? 'Montant' : 'Montant payé, Description, Pourquoi')
  await expect(missing).toBeInViewport({ ratio: 1 })
  await form.locator('input[name=amount]').fill('25 000')
  await expect(missing).toHaveCount(0)
  // Un champ d'une étape repliée devenu faux : on y revient, au lieu de ne rien faire.
  await nextStep(page)
  await form.locator('input[name=description]').fill('Taxi')
  await form.locator('input[name=rationale]').fill('Rendez-vous')
  await nextStep(page)
  await form.locator('input[name=amount]').evaluate((input: HTMLInputElement) => {
    input.value = ''
  })
  await form.getByRole('button', { name: 'Enregistrer' }).click()
  await expect(form.locator('input[name=amount]')).toBeVisible()
  await expect(missing).toContainText('Montant')
  expect(calls).toHaveLength(0)
})

test('with expenses already there, the form opens on demand', async ({ page }) => {
  await mock(page, [EXPENSE])
  await page.goto('/expenses')
  await expect(page.getByTestId('expense-submit')).toHaveCount(0)
  await page.getByTestId('expense-new').click()
  await page.getByTestId('start-paid').click()
  await expect(page.getByTestId('expense-submit')).toBeVisible()
})

test('the expected validator approves or rejects with a reason', async ({ page }) => {
  const calls = await mock(page, [EXPENSE])
  await page.goto('/expenses')
  await expect(page.getByTestId('expense')).toHaveCount(1)
  await page.getByTestId('expense').getByRole('button').click()
  await expect(page.getByTestId('expense-sheet')).toContainText('Rendez-vous chez le partenaire')
  await page.getByTestId('expense-approve').click()
  await expect.poll(() => calls.at(-1)?.url).toContain('/api/expenses/e-1/approve')
  await page.getByTestId('expense-reject').click()
  await page.locator('input[name=reason]').fill('Justificatif illisible')
  await page.getByTestId('expense-reject-confirm').click()
  await expect.poll(() => calls.at(-1)?.url).toContain('/api/expenses/e-1/reject')
  expect(calls.at(-1)?.body).toEqual({ reason: 'Justificatif illisible' })
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/expenses-${test.info().project.name}.png`,
      fullPage: true,
    })
})

test('a card or a chip shows only the expenses it counts', async ({ page }) => {
  await mock(page, [
    EXPENSE,
    {
      ...EXPENSE,
      id: 'e-2',
      description: 'Carburant',
      status: 'approved',
      can_decide: false,
      payment_status: 'to_pay',
    },
    { ...EXPENSE, id: 'e-3', description: 'Flyers', status: 'rejected', can_decide: false },
  ])
  await page.goto('/expenses')
  await expect(page.getByTestId('expense')).toHaveCount(3)
  await page.getByTestId('expense-card-decide').click()
  await expect(page.getByTestId('expense')).toHaveCount(1)
  await page.getByRole('button', { name: 'À payer 1', exact: true }).click()
  await expect(page.getByTestId('expense')).toContainText('Carburant')
  await page.getByRole('button', { name: 'Toutes 3' }).click()
  await expect(page.getByTestId('expense')).toHaveCount(3)
  // Depuis l'accueil, l'adresse ouvre directement la bonne liste.
  await page.goto('/expenses#decide')
  await page.reload()
  await expect(page.getByTestId('expense')).toHaveCount(1)
})

test('nothing to decide without the right: no buttons', async ({ page }) => {
  await mock(page, [{ ...EXPENSE, can_decide: false, mine: true }])
  await page.goto('/expenses')
  await expect(page.getByTestId('expense')).toHaveCount(1)
  await page.getByTestId('expense').getByRole('button').click()
  await expect(page.getByTestId('expense-sheet')).toBeVisible()
  await expect(page.getByTestId('expense-approve')).toHaveCount(0)
})

test('the author adds the missing receipt afterwards', async ({ page }) => {
  const calls = await mock(page, [{ ...EXPENSE, can_decide: false, mine: true, files: 0 }])
  await page.goto('/expenses')
  await expect(page.getByTestId('expense')).toHaveCount(1)
  await page.getByTestId('expense').getByRole('button').click()
  await page.getByTestId('receipt-add').setInputFiles({
    name: 'recu.jpg',
    mimeType: 'image/jpeg',
    buffer: Buffer.from([0xff, 0xd8, 0xff]),
  })
  await expect.poll(() => calls.at(-1)?.url).toContain('/api/expenses/e-1/files')
  expect(calls.at(-1)?.body).toEqual({ file_ids: ['f-1'] })
})

test('an external shareholder sees totals and large expenses only', async ({ page }) => {
  await page.route('**/api/expenses', (route) =>
    json(route, 403, { detail: { code: 'forbidden', message: 'Accès refusé.' } }),
  )
  await page.route('**/api/expenses/summary', (route) =>
    json(route, 200, {
      threshold_xaf: '5000000',
      totals: [
        {
          period: '2026-11-01',
          department: 'Opérations',
          category: 'Transport',
          total_xaf: '6200000',
        },
      ],
      large: [
        {
          spent_on: '2026-11-10',
          department: 'Opérations',
          category: 'Transport',
          amount_xaf: '6000000',
          description: 'Achat de deux scooters',
          rationale: 'Livraisons',
        },
      ],
    }),
  )
  await page.goto('/expenses')
  await expect(page.getByTestId('expense-totals')).toContainText('6 200 000')
  await expect(page.getByTestId('expense-large').locator('li')).toHaveCount(1)
  await expect(page.getByTestId('expense-submit')).toHaveCount(0)
})

test('finance marks an approved expense as paid, or cancels it with a reason', async ({ page }) => {
  const approved = {
    ...EXPENSE,
    status: 'approved',
    can_decide: false,
    payment_status: 'to_pay',
    can_settle: true,
  }
  const calls = await mock(page, [approved])
  await page.goto('/expenses')
  await expect(page.getByTestId('expense-payment')).toHaveAttribute('data-payment', 'to_pay')
  await page.getByTestId('expense').getByRole('button').click()
  await page.getByTestId('expense-pay').click()
  await chooseDay(page, 'paid_on', '2026-11-12')
  await page.getByTestId('expense-pay-reference').click()
  await page.locator('input[name=reference]').fill('VIR-0042')
  await page.getByTestId('expense-pay-confirm').click()
  await expect.poll(() => calls.at(-1)?.url).toContain('/api/expenses/e-1/pay')
  expect(calls.at(-1)?.body).toEqual({ paid_on: '2026-11-12', reference: 'VIR-0042' })
  await page.getByTestId('expense-cancel').click()
  await page.locator('input[name=cancel_reason]').fill('Fournisseur remboursé autrement')
  await page.getByTestId('expense-cancel-confirm').click()
  await expect.poll(() => calls.at(-1)?.url).toContain('/api/expenses/e-1/cancel')
  expect(calls.at(-1)?.body).toEqual({ reason: 'Fournisseur remboursé autrement' })
  if (process.env.JINI_SCREENSHOTS)
    await page.getByTestId('expense-sheet').screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/payment-${test.info().project.name}.png`,
    })
})

test('the author sees the payment status without any payment action', async ({ page }) => {
  await mock(page, [
    {
      ...EXPENSE,
      status: 'approved',
      can_decide: false,
      mine: true,
      payment_status: 'paid',
      paid_on: '2026-11-12',
    },
  ])
  await page.goto('/expenses')
  await expect(page.getByTestId('expense-payment')).toHaveAttribute('data-payment', 'paid')
  await page.getByTestId('expense').getByRole('button').click()
  await expect(page.getByTestId('expense-pay')).toHaveCount(0)
})

test('finance shows the payout method of an employee advance before paying', async ({ page }) => {
  await mock(page, [
    {
      ...EXPENSE,
      status: 'approved',
      can_decide: false,
      payment_status: 'to_pay',
      can_settle: true,
    },
  ])
  await page.route('**/api/expenses/e-1/payout-method', (route) =>
    json(route, 200, {
      kind: 'bank',
      holder: 'Eli Fictif',
      rib: 'GA0214000101234567890AB',
      operator: null,
      phone: null,
      recorded_at: '2026-11-17T10:00:00Z',
    }),
  )
  await page.goto('/expenses')
  await page.getByTestId('expense').getByRole('button').click()
  await page.getByTestId('expense-payout-show').click()
  await expect(page.getByTestId('expense-payout')).toContainText('GA0214000101234567890AB')
})

const PAID = {
  ...EXPENSE,
  status: 'approved',
  can_decide: false,
  payment_status: 'paid',
  paid_on: '2026-11-12',
}
const CORRECTION = {
  id: 'x-1',
  difference_xaf: '-5000',
  rationale: 'Reçu relu : 20 000',
  by: 'Fania Finance',
  at: '2026-11-14T09:00:00Z',
  status: 'proposed',
  rejection_reason: null,
  can_decide: false,
}
const shot = (page: Page, name: string) =>
  process.env.JINI_SCREENSHOTS
    ? page.screenshot({
        path: `${process.env.JINI_SCREENSHOTS}/${name}-${test.info().project.name}.png`,
      })
    : null

test('finance proposes the exact amount of a paid expense', async ({ page }) => {
  const calls = await mock(page, [{ ...PAID, can_correct: true }])
  await page.goto('/expenses')
  await page.getByTestId('expense').getByRole('button').click()
  await page.getByTestId('expense-correct').click()
  await page.locator('input[name=exact_amount]').fill('20 000')
  await page.locator('input[name=correction_rationale]').fill('Reçu relu')
  await shot(page, 'correction-propose')
  await page.getByTestId('expense-correct-confirm').click()
  await expect.poll(() => calls.at(-1)?.url).toContain('/api/expenses/e-1/corrections')
  expect(calls.at(-1)?.body).toEqual({ amount_xaf: '20000', rationale: 'Reçu relu' })
})

test('the president approves or refuses a correction, with a reason', async ({ page }) => {
  const calls = await mock(page, [{ ...PAID, corrections: [{ ...CORRECTION, can_decide: true }] }])
  await page.goto('/expenses')
  await page.getByTestId('expense').getByRole('button').click()
  await expect(page.getByTestId('expense-corrections')).toContainText(/-5\s000/)
  await shot(page, 'correction-decide')
  await page.getByTestId('correction-approve').click()
  await expect.poll(() => calls.at(-1)?.url).toContain('/e-1/corrections/x-1/approve')
  await page.getByTestId('correction-reject').click()
  await page.locator('input[name=correction_reason]').fill('Le reçu dit 25 000')
  await page.getByTestId('correction-reject-confirm').click()
  await expect.poll(() => calls.at(-1)?.url).toContain('/e-1/corrections/x-1/reject')
  expect(calls.at(-1)?.body).toEqual({ reason: 'Le reçu dit 25 000' })
})

test('everyone who sees the expense reads both amounts, without any action', async ({ page }) => {
  await mock(page, [
    {
      ...PAID,
      mine: true,
      amount_xaf: '20000',
      initial_xaf: '25000',
      corrections: [{ ...CORRECTION, status: 'approved' }],
    },
  ])
  await page.goto('/expenses')
  await page.getByTestId('expense').getByRole('button').click()
  await expect(page.locator('.sheet-amount')).toContainText(/20\s000/)
  await expect(page.locator('.details')).toContainText(/25\s000/)
  await expect(page.getByTestId('expense-correct')).toHaveCount(0)
  await expect(page.getByTestId('correction-approve')).toHaveCount(0)
})

test('an upcoming expense shows its due date and turns overdue', async ({ page }) => {
  await mock(page, [
    {
      ...EXPENSE,
      status: 'approved',
      can_decide: false,
      due_on: '2026-11-15',
      payment_status: 'overdue',
    },
  ])
  await page.goto('/expenses')
  await expect(page.getByTestId('expense-payment')).toHaveAttribute('data-payment', 'overdue')
  await page.getByTestId('expense').getByRole('button').click()
  await expect(page.getByTestId('expense-due')).toContainText('15 novembre')
})

test('whoever sees the expense opens its receipt from the sheet', async ({ page }) => {
  await mock(page, [EXPENSE])
  await page.route('**/api/expenses/e-1/files', (route) =>
    json(route, 200, {
      files: [
        {
          id: 'f-1',
          name: 'recu-taxi.png',
          kind: 'png',
          size_bytes: 68,
          uploaded_at: '2026-11-10T09:00:00Z',
        },
      ],
    }),
  )
  await page.route('**/api/expenses/e-1/files/f-1/link', (route) =>
    json(route, 200, {
      url: '/api/expenses/files/download/jeton',
      expires_at: '2026-11-10T09:01:00Z',
    }),
  )
  await page.route('**/api/expenses/files/download/jeton', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'image/png',
      body: Buffer.from(
        'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
        'base64',
      ),
    }),
  )
  await page.goto('/expenses')
  await page.getByTestId('expense').getByRole('button').click()
  // La dépense d'un autre : on voit le justificatif, on n'en ajoute pas.
  await expect(page.getByTestId('receipt-add')).toHaveCount(0)
  await page.getByTestId('receipt-open').click()
  const image = page.getByRole('img', { name: 'recu-taxi.png' })
  await expect(image).toBeVisible()
  expect(await image.evaluate((node: HTMLImageElement) => node.naturalWidth)).toBe(1)
  // Échap ferme l'image, pas la fiche.
  await page.keyboard.press('Escape')
  await expect(image).toHaveCount(0)
  await expect(page.getByTestId('expense-sheet')).toBeVisible()
})

test('a refused expense keeps the window open with what was typed', async ({ page }) => {
  await mock(page, [EXPENSE])
  await page.route('**/api/expenses', (route) =>
    route.request().method() === 'POST'
      ? json(route, 422, { detail: { code: 'expense_in_future', message: 'x' } })
      : route.fallback(),
  )
  await page.goto('/expenses')
  await page.getByTestId('expense-new').click()
  await page.getByTestId('start-paid').click()
  const form = page.getByTestId('expense-submit')
  await form.locator('input[name=amount]').fill('1000')
  await nextStep(page)
  await form.locator('input[name=description]').fill('Essai')
  await form.locator('input[name=rationale]').fill('Pour voir')
  await nextStep(page)
  await form.getByRole('button', { name: 'Enregistrer' }).click()
  await expect(page.getByRole('dialog').getByRole('alert')).toContainText('datée du futur')
  await expect(form.locator('input[name=description]')).toHaveValue('Essai')
})

test('blocked expenses have their own filter', async ({ page }) => {
  await mock(page, [
    EXPENSE,
    { ...EXPENSE, id: 'e-2', status: 'rejected', can_decide: false },
    { ...EXPENSE, id: 'e-3', description: 'Loyer', status: 'blocked', can_decide: false },
    {
      ...EXPENSE,
      id: 'e-4',
      description: 'Carburant',
      status: 'approved',
      can_decide: false,
      payment_status: 'blocked',
    },
  ])
  await page.goto('/expenses')
  await page.getByRole('button', { name: 'Bloquées 2' }).click()
  await expect(page.getByTestId('expense')).toHaveCount(2)
})

test('the page behind an open window does not scroll', async ({ page }) => {
  await mock(
    page,
    Array.from({ length: 12 }, (_, i) => ({ ...EXPENSE, id: `e-${i}` })),
  )
  await page.goto('/expenses')
  await page.getByTestId('expense-new').click()
  await expect(page.locator('dialog:modal')).toBeVisible()
  await expect(page.locator('html')).toHaveCSS('overflow-y', 'hidden')
  await page.keyboard.press('Escape')
  await expect(page.locator('dialog:modal')).toHaveCount(0)
  await expect(page.locator('html')).not.toHaveCSS('overflow-y', 'hidden')
})

test('a huge amount wraps instead of widening the page', async ({ page }) => {
  await mock(page, [
    { ...EXPENSE, amount_original: '9999999999999999', amount_xaf: '9999999999999999' },
  ])
  await page.goto('/expenses')
  await expect(page.getByTestId('expense').first()).toBeVisible()
  const extra = () => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(await extra()).toBeLessThanOrEqual(0)
  // Les autres montants, eux, tiennent toujours sur une ligne.
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/montant-${test.info().project.name}.png`,
    })
})

test('the author cancels an expense not yet validated, with a reason', async ({ page }) => {
  const calls = await mock(page, [
    { ...EXPENSE, can_decide: false, mine: true, can_withdraw: true },
    { ...EXPENSE, id: 'e-2', status: 'cancelled', can_decide: false, mine: true, files: 0 },
  ])
  await page.goto('/expenses')
  // Annulée, elle ne réclame plus son reçu.
  await expect(page.getByTestId('expense-missing-receipt')).toHaveCount(0)
  await page.locator('[data-testid=expense][data-status=submitted]').getByRole('button').click()
  await page.getByTestId('expense-withdraw').click()
  await page.locator('input[name=reason]').fill('Saisie en double')
  if (process.env.JINI_SCREENSHOTS)
    await page.getByTestId('expense-sheet').screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/withdraw-${test.info().project.name}.png`,
    })
  await page.getByTestId('expense-withdraw-confirm').click()
  await expect.poll(() => calls.at(-1)?.url).toContain('/api/expenses/e-1/withdraw')
  expect(calls.at(-1)?.body).toEqual({ reason: 'Saisie en double' })
})

test('a number too long is refused with a clear message before sending', async ({ page }) => {
  await mock(page)
  await page.goto('/expenses')
  await page.getByTestId('expense-new').click()
  await page.getByTestId('start-paid').click()
  const form = page.getByTestId('expense-submit')
  const amount = form.locator('input[name=amount]')
  const message = () => amount.evaluate((field) => (field as HTMLInputElement).validationMessage)
  // Au téléphone, l'étape suivante ; à l'ordinateur, l'envoi.
  const next = page.getByTestId('step-next').or(form.locator('button[type=submit]'))
  await amount.fill('9'.repeat(16))
  await next.filter({ visible: true }).click()
  expect(await message()).toContain('15')
  // Corrigé, le champ se débloque.
  await amount.fill('9'.repeat(15))
  await next.filter({ visible: true }).click()
  expect(await message()).toBe('')
})

test('the longest amount never covers the choice of currency', async ({ page }) => {
  await mock(page)
  await page.goto('/expenses')
  await page.getByTestId('expense-new').click()
  await page.getByTestId('start-paid').click()
  const field = page.getByTestId('expense-submit').locator('.amount-field')
  await field.locator('input[name=amount]').fill('999 999 999 999 999')
  if (process.env.JINI_SCREENSHOTS)
    await field.screenshot({
      animations: 'disabled',
      path: `${process.env.JINI_SCREENSHOTS}/long-amount-${test.info().project.name}.png`,
    })
  // Les deux places au même instant : la fenêtre glisse encore en s'ouvrant.
  const apart = await field.evaluate((box) => {
    const unit = box.querySelector('label > span > span')?.getBoundingClientRect()
    const choice = box.querySelector('[role=radiogroup]')?.getBoundingClientRect()
    if (!unit || !choice) throw new Error('champ introuvable')
    return unit.right <= choice.left || choice.top >= unit.bottom
  })
  expect(apart).toBe(true)
  // Tout le nombre se lit, sans défiler dans le champ.
  const hidden = await field
    .locator('input[name=amount]')
    .evaluate((input) => input.scrollWidth - input.clientWidth)
  expect(hidden).toBeLessThanOrEqual(1)
})
