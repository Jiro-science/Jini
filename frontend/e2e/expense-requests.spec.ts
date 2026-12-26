// Demandes de dépense (#249, ADR-0066), API simulée : demander, valider, verser une avance, la
// justifier, clôturer, sur ordinateur et téléphone. Les règles (circuit, plafond, périmètre,
// coordonnées) sont vérifiées par test_expense_requests.py et test_policies_expense_requests.py.
import { expect, test, type Page, type Route } from '@playwright/test'

import { choose, nextStep } from './forms.ts'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const ID = '7d0f3a52-1111-4222-8333-444455556666'
const REQUEST = {
  id: ID,
  description: 'Mission à Port-Gentil',
  rationale: 'Ouvrir la station',
  department_id: 'd-1',
  department: 'Opérations',
  category: 'Transport',
  amount_original: '200000.00',
  currency: 'XAF',
  amount_xaf: '200000',
  granted_xaf: '0',
  paid_xaf: '0',
  left_xaf: '0',
  ceiling_xaf: '0',
  to_return_xaf: '0',
  missing_xaf: '0',
  wanted_on: '2026-11-20',
  funding: 'advance',
  beneficiary_id: null,
  beneficiary: null,
  payee: null as object | null,
  conflict: null,
  conflict_reason: null,
  objective: null,
  program: null,
  phase: null,
  periodicity: null,
  durable: false,
  author: 'Eli Employé',
  mine: false,
  submitted_at: '2026-11-10T09:00:00Z',
  status: 'submitted',
  over_budget: false,
  until: null,
  quotes: 0,
  receipts: 0,
  installments: [],
  payments: [] as object[],
  steps: [] as object[],
  surpluses: [],
  surplus_of_id: null,
  shared_with: [],
  commitment_id: null,
  pay_by: null,
  can_decide: false,
  can_withdraw: false,
  can_add: false,
  can_pay: false,
  can_justify: false,
  can_return: false,
  can_close: false,
  can_extend: false,
  can_ask_more: false,
  can_make_asset: false,
}
const APPROVED = {
  ...REQUEST,
  status: 'approved',
  granted_xaf: '200000',
  left_xaf: '200000',
  ceiling_xaf: '220000',
  steps: [step('approved', '2026-11-11T09:00:00Z')],
}
const PAID = {
  ...APPROVED,
  status: 'to_justify',
  paid_xaf: '200000',
  left_xaf: '0',
  payments: [
    {
      expense_id: 'e-1',
      amount_xaf: '200000',
      rationale: 'Ouvrir la station',
      spent_on: '2026-11-12',
      status: 'paid',
      paid_on: '2026-11-12',
      at: '2026-11-12T09:00:00Z',
      means: 'mobile_money',
      files: 0,
    },
  ],
}

function step(kind: string, at: string) {
  return { kind, by: 'Rose Responsable', at, reason: null, until: null, spent_xaf: null }
}

const PAYEE = {
  id: 'p-1',
  name: 'Sofratel',
  kind: 'company',
  status: 'to_verify',
  can_change: true,
  can_verify: true,
  can_archive: true,
}

/** Chaque envoi avance la liste d'un cran : l'écran relit toujours le serveur. */
async function mock(page: Page, states: object[][], payees: object[] = []) {
  const calls: { path: string; body: Record<string, unknown> }[] = []
  let at = 0
  await page.clock.setFixedTime('2026-11-17T09:00:00')
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-17T17:00:00Z' }),
  )
  await page.route('**/api/files', (route) =>
    json(route, 201, {
      id: 'f-1',
      name: 'recu.pdf',
      kind: 'pdf',
      size_bytes: 3,
      uploaded_at: '2026-11-10T09:00:00Z',
    }),
  )
  await page.route('**/api/expenses', (route) =>
    json(route, 200, {
      expenses: [],
      categories: [{ id: 'c-1', name: 'Transport' }],
      departments: [{ id: 'd-1', name: 'Opérations' }],
      can_manage_categories: false,
    }),
  )
  await page.route('**/api/expense-payees**', (route) => {
    const path = new URL(route.request().url()).pathname
    if (route.request().method() === 'POST') {
      calls.push({ path, body: route.request().postDataJSON() })
      return json(route, 200, PAYEE)
    }
    if (path.endsWith('/payout'))
      return json(route, 200, {
        method_id: 'm-1',
        contact: null,
        payout: {
          kind: 'bank',
          holder: 'Sofratel SARL',
          rib: 'GA214000300001234567890',
          operator: null,
          phone: null,
        },
      })
    return json(route, 200, { payees })
  })
  await page.route('**/api/expense-requests**', (route) => {
    const url = new URL(route.request().url())
    if (route.request().method() === 'POST') {
      calls.push({ path: url.pathname, body: route.request().postDataJSON() })
      at = Math.min(at + 1, states.length - 1)
      return json(route, 200, {})
    }
    if (url.pathname.endsWith('/choices'))
      return json(route, 200, {
        people: [{ id: 'u-2', name: 'Awa Collègue' }],
        departments: [
          { id: 'd-1', name: 'Opérations' },
          { id: 'd-2', name: 'Technique' },
        ],
        objectives: [],
        programs: [],
        margin_percent: 10,
        deposit_max_percent: 50,
        expiry_days: 90,
      })
    if (url.pathname.endsWith('/room'))
      return json(route, 200, { budget_xaf: '300000', left_xaf: '150000' })
    if (url.pathname.endsWith('/files')) return json(route, 200, { files: [] })
    return json(route, 200, { requests: states[at] })
  })
  return calls
}

test('an employee asks for an expense and sees what is left of the budget', async ({
  page,
  isMobile,
}) => {
  const calls = await mock(page, [[], [REQUEST]])
  await page.goto('/expenses')
  await page.getByTestId('expense-new').click()
  // Le choix d'abord, seul à l'écran ; il se change ensuite sans fermer.
  await expect(page.getByRole('dialog').locator('input')).toHaveCount(0)
  await page.getByTestId('start-paid').click()
  await expect(page.getByTestId('expense-submit')).toBeVisible()
  await page.getByTestId('start-change').click()
  await page.getByTestId('start-ask').click()
  await expect(page.getByTestId('start-chosen')).toHaveAttribute('data-start', 'ask')
  const form = page.getByTestId('request-submit')
  await form.locator('input[name=amount]').fill('100 000')
  await expect(page.getByTestId('request-room')).toContainText('50')
  await form.locator('input[name=amount]').fill('200 000')
  await expect(page.getByTestId('request-room')).toHaveAttribute('data-over', 'true')
  await form.locator('input[name=description]').fill('Mission à Port-Gentil')
  // Bien ou dépense courante : rien de choisi d'avance, et l'on ne passe pas sans répondre.
  await expect(form.locator('input[name=nature]:checked')).toHaveCount(0)
  expect(
    await form
      .locator('input[name=nature]')
      .first()
      .evaluate((field: HTMLInputElement) => field.validity.valueMissing),
  ).toBe(true)
  await choose(form, 'nature', 'asset')
  await form.locator('input[name=rationale]').fill('Ouvrir la station')
  await form.locator('input[name=wanted_on]').fill('2026-11-20')
  await nextStep(page)
  // La finance paie, sauf choix contraire.
  await expect(form.locator('input[name=funding][value=company]')).toBeChecked()
  await choose(form, 'funding', 'advance')
  await choose(form, 'who', 'colleague')
  await form.locator('select[name=beneficiary]').selectOption('u-2')
  await page.getByTestId('request-split').click()
  const deposit = form.locator('input[name=percent-0]')
  await expect(deposit).toBeVisible()
  // Au téléphone, le clavier ne s'ouvre pas tout seul.
  if (!isMobile) await expect(deposit).toBeFocused()
  await nextStep(page)
  await page.getByTestId('request-save').click()
  await expect(form).toBeHidden()
  await expect(page.getByTestId('request')).toHaveCount(1)
  expect(calls).toHaveLength(1)
  expect(calls[0]?.body).toMatchObject({
    amount: '200000',
    funding: 'advance',
    durable: true,
    beneficiary_id: 'u-2',
    payee_id: null,
    wanted_on: '2026-11-20',
    share: null,
    installments: [
      { due_on: '2026-11-20', percent: 40 },
      { due_on: '2026-12-20', percent: 60 },
    ],
  })
})

test('a new payee is created without leaving the request', async ({ page }) => {
  const calls = await mock(page, [[]])
  await page.goto('/expenses#demander')
  const form = page.getByTestId('request-submit')
  await form.locator('input[name=amount]').fill('100 000')
  await form.locator('input[name=description]').fill('Deux ordinateurs')
  await choose(form, 'nature', 'current')
  await form.locator('input[name=rationale]').fill('Remplacer les postes')
  await form.locator('input[name=wanted_on]').fill('2026-11-20')
  await nextStep(page)
  await choose(form, 'who', 'outside')
  await page.getByTestId('request-payee-new').click()
  const payee = page.getByTestId('payee-form')
  await payee.locator('input[name=name]').fill('Sofratel')
  await choose(payee, 'means', 'bank')
  await payee.locator('input[name=holder]').fill('Sofratel SARL')
  await payee.locator('input[name=rib]').fill('GA21 4000 3000 0123 4567 890')
  await page.getByTestId('payee-save').click()
  await expect(payee).toBeHidden()
  await expect(form.locator('select[name=payee]')).toHaveValue('p-1')
  // La saisie de la demande est toujours là.
  await nextStep(page)
  await page.getByTestId('request-save').click()
  await expect.poll(() => calls.length).toBe(2)
  expect(calls[0]?.body).toMatchObject({ name: 'Sofratel', kind: 'company' })
  expect(calls[1]?.body).toMatchObject({
    description: 'Deux ordinateurs',
    durable: false,
    payee_id: 'p-1',
  })
})

test('the head approves, or refuses with a reason', async ({ page }) => {
  const waiting = { ...REQUEST, can_decide: true }
  const calls = await mock(page, [[waiting], [APPROVED]])
  await page.goto(`/expenses#demande-${ID}`)
  const sheet = page.getByTestId('request-sheet')
  await expect(sheet).toContainText('Mission à Port-Gentil')
  await page.getByTestId('request-reject').click()
  await sheet.getByRole('button', { name: 'Revenir' }).click()
  await page.getByTestId('request-approve').click()
  await expect(page.getByTestId('request-track')).toHaveAttribute('data-done', '2')
  expect(calls.map((c) => c.path)).toEqual([`/api/expense-requests/${ID}/approve`])
})

test('an advance is paid, justified, given back and closed', async ({ page }) => {
  const justified = {
    ...PAID,
    to_return_xaf: '50000',
    can_return: true,
    steps: [...PAID.steps, step('justified', '2026-11-15T09:00:00Z')],
  }
  const calls = await mock(page, [
    [{ ...APPROVED, can_pay: true, pay_by: '2026-11-20' }],
    [{ ...PAID, can_justify: true }],
    [justified],
    [{ ...justified, to_return_xaf: '0', paid_xaf: '150000', can_return: false, can_close: true }],
    [{ ...PAID, status: 'closed', paid_xaf: '150000' }],
  ])
  await page.goto('/expenses#demandes')
  await expect(page.getByTestId('requests-count')).toHaveText('1')
  await page.getByTestId('requests-waiting').getByRole('button').click()
  const sheet = page.getByTestId('request-sheet')
  // Aucun mot coupé ni débordant dans l'avancement, même sur le plus petit écran.
  const size = page.viewportSize()
  if (size && size.width < 720) {
    for (const width of [320, 360, size.width]) {
      await page.setViewportSize({ width, height: size.height })
      const wrong = await page.getByTestId('request-track').evaluate((track) => {
        const steps = [...track.querySelectorAll('li')]
        const range = document.createRange()
        const edge = track.closest('.sheet')?.getBoundingClientRect().right ?? innerWidth
        return steps.filter((step) => {
          range.selectNodeContents(step)
          const lines = new Set([...range.getClientRects()].map((r) => Math.round(r.top))).size
          const text = range.getBoundingClientRect()
          return (
            lines > 1 || text.right > edge || text.right > step.getBoundingClientRect().right + 1
          )
        }).length
      })
      expect(wrong, `à ${width} px`).toBe(0)
    }
  }
  if (process.env.JINI_SCREENSHOTS)
    await sheet.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/avancement-${test.info().project.name}.png`,
    })

  await page.getByTestId('request-pay').click()
  // Mobile money d'abord, pour une avance.
  await expect(sheet.locator('input[name=means][value=mobile_money]')).toBeChecked()
  await expect(sheet.locator('input[name=part_amount]')).toHaveValue('200 000')
  await page.getByTestId('request-part-confirm').click()
  await expect(page.getByTestId('request-payment')).toHaveAttribute('data-status', 'paid')

  await page.getByTestId('request-justify').click()
  await sheet.locator('input[name=spent]').fill('150 000')
  await expect(sheet).toContainText('à rendre à la finance')
  await page
    .getByTestId('request-justify-files')
    .setInputFiles({ name: 'recu.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF') })
  await page.getByTestId('request-justify-confirm').click()
  await expect(page.getByTestId('request-to-return')).toBeVisible()

  await page.getByTestId('request-return').click()
  await page.getByTestId('request-return-confirm').click()
  await expect(page.getByTestId('request-to-return')).toBeHidden()
  await page.getByTestId('request-close').click()
  await expect(page.getByTestId('request-track')).toHaveAttribute('data-done', '5')

  const today = '2026-11-17'
  expect(calls).toEqual([
    {
      path: `/api/expense-requests/${ID}/pay`,
      body: {
        amount: '200000',
        spent_on: today,
        rationale: null,
        file_ids: [],
        pay: { paid_on: today, reference: null, means: 'mobile_money' },
      },
    },
    {
      path: `/api/expense-requests/${ID}/justify`,
      body: { spent_xaf: '150000', purchased_on: today, file_ids: ['f-1'] },
    },
    { path: `/api/expense-requests/${ID}/return`, body: { returned_on: today } },
    { path: `/api/expense-requests/${ID}/close`, body: {} },
  ])
})

test('paying more than agreed asks why, and a refusal keeps the form', async ({ page }) => {
  await mock(page, [[{ ...APPROVED, funding: 'company', can_pay: true }]])
  await page.route(`**/api/expense-requests/${ID}/pay`, (route) =>
    json(route, 409, {
      detail: { code: 'payee_to_verify', message: 'Coordonnées du bénéficiaire à vérifier.' },
    }),
  )
  await page.goto(`/expenses#demande-${ID}`)
  const sheet = page.getByTestId('request-sheet')
  await page.getByTestId('request-pay').click()
  await expect(sheet.locator('input[name=part_why]')).toHaveCount(0)
  await sheet.locator('input[name=part_amount]').fill('210 000')
  await sheet.locator('input[name=part_why]').fill('Prix monté')
  await choose(sheet, 'means', 'transfer')
  await page.getByTestId('request-part-confirm').click()
  await expect(sheet.getByRole('alert')).toBeVisible()
  await expect(sheet.locator('input[name=part_amount]')).toHaveValue('210 000')
})

test('the finance reads the bank details before verifying a payee', async ({ page }) => {
  const calls = await mock(page, [[]], [PAYEE])
  await page.goto('/expenses#demandes')
  await page.getByTestId('payee').first().getByRole('button').click()
  await expect(page.getByTestId('payee-sheet')).not.toContainText('GA21')
  await expect(page.getByTestId('payee-verify')).toBeDisabled()
  await page.getByTestId('payee-payout-show').click()
  await expect(page.getByTestId('payee-payout')).toContainText('GA214000300001234567890')
  await page.getByTestId('payee-verify').click()
  await expect.poll(() => calls.length).toBe(1)
  expect(calls[0]).toEqual({ path: '/api/expense-payees/p-1/verify', body: { method_id: 'm-1' } })
})

test('expenses stay usable when the requests cannot be read', async ({ page }) => {
  await mock(page, [[]])
  await page.route('**/api/expense-requests', (route) => json(route, 500, {}))
  await page.goto('/expenses')
  await expect(page.getByTestId('expense-new')).toBeVisible()
  await expect(page.getByTestId('tab-requests')).toHaveCount(0)
})

test('a durable purchase fills its asset record', async ({ page }) => {
  const closed = { ...PAID, status: 'closed', durable: true, can_make_asset: true }
  await mock(page, [[closed]])
  const posted: Record<string, unknown>[] = []
  await page.route('**/api/assets', (route) => {
    if (route.request().method() === 'POST') {
      posted.push(route.request().postDataJSON() as Record<string, unknown>)
      return json(route, 201, {})
    }
    return json(route, 200, {
      assets: [],
      departments: [{ id: 'd-1', name: 'Opérations' }],
      people: [],
      expense_categories: [],
      in_kind_movements: [],
      can_declare: true,
    })
  })
  await page.goto(`/expenses#demande-${ID}`)
  await page.getByTestId('request-asset').click()
  await expect(page.getByTestId('asset-bought')).toContainText('200')
  await expect(page.locator('input[name=amount]')).toHaveCount(0)
  await page.getByTestId('asset-declare-submit').click()
  await expect.poll(() => posted.length).toBe(1)
  expect(posted[0]).toMatchObject({ request_id: ID, department_id: 'd-1', origin: 'purchase' })
  expect(posted[0]).not.toHaveProperty('amount')
})

test('large amounts stay inside their boxes', async ({ page }) => {
  const large = { granted_xaf: '125000000', paid_xaf: '98500000', left_xaf: '26500000' }
  await mock(page, [[{ ...APPROVED, ...large, status: 'paying' }]])
  await page.goto(`/expenses#demande-${ID}`)
  const boxes = page.getByTestId('request-amounts').locator('dd')
  await expect(boxes).toHaveCount(3)
  const beyond = await boxes.evaluateAll((all) => all.map((e) => e.scrollWidth - e.clientWidth))
  expect(Math.max(...beyond)).toBeLessThanOrEqual(0)
})
