// Ce qui n'est pas décidé reste réglable (porteur, 18/11/2026), API simulée : le Président
// change un réglage avec un pourquoi ; la finance propose une méthode d'intérêts, le Président
// la valide. Les règles (bornes, circuit, calcul) sont vérifiées par les tests backend.
import { expect, test, type Page, type Route } from '@playwright/test'

import { choose } from './forms.ts'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

async function base(page: Page, permissions: string[]) {
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-17T17:00:00Z' }),
  )
  await page.route('**/api/me', (route) =>
    json(route, 200, {
      user_id: 'u-1',
      connected_at: '2026-11-18T08:00:00Z',
      session_expires_at: '2026-11-18T20:00:00Z',
      previous_login_at: null,
      functions: [],
      capacities: [],
      permissions,
      passkey_count: 2,
      passkey_required: false,
      second_passkey_required: false,
      bootstrap_review_pending: false,
    }),
  )
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow).toBeLessThanOrEqual(0)
}

test('the President changes a setting with a reason', async ({ page }) => {
  await base(page, ['settings.read', 'settings.manage'])
  const calls: unknown[] = []
  await page.route('**/api/settings', (route) => {
    if (route.request().method() === 'POST') {
      calls.push(route.request().postDataJSON())
      return json(route, 200, { key: 'commitment_lead_days', value: '10' })
    }
    return json(route, 200, {
      settings: [
        {
          key: 'commitment_lead_days',
          kind: 'days',
          minimum: 1,
          maximum: 90,
          value: '15',
          source: 'config',
        },
        {
          key: 'loan_interest_needs_president',
          kind: 'yes_no',
          minimum: 0,
          maximum: 1,
          value: '1',
          source: 'config',
        },
      ],
      history: [],
    })
  })
  await page.goto('/reglages')
  // Une catégorie, ses réglages, puis un réglage.
  await page.locator('a[href="#finances"]').click()
  const lead = page.locator('[data-key=commitment_lead_days]')
  await expect(lead.getByTestId('setting-value')).toHaveText('15 jours')
  await lead.getByTestId('setting-edit').click()
  await lead.locator('input[name=value]').fill('10')
  await lead.locator('input[name=rationale]').fill('Trésorerie serrée')
  await lead.getByTestId('setting-submit').click()
  await expect.poll(() => calls.length).toBe(1)
  expect(calls[0]).toEqual({
    key: 'commitment_lead_days',
    value: '10',
    rationale: 'Trésorerie serrée',
  })
  await expect(page.locator('[data-key=loan_interest_needs_president]')).toContainText('Oui')
  // La recherche traverse les catégories.
  await page.getByTestId('settings-search').fill('interets')
  await expect(page.getByTestId('setting')).toHaveCount(1)
  await noOverflow(page)
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/settings-${test.info().project.name}.png`,
      fullPage: true,
    })
})

test('a reader without the right sees no edit button', async ({ page }) => {
  await base(page, ['settings.read'])
  await page.route('**/api/settings', (route) =>
    json(route, 200, {
      settings: [
        {
          key: 'file_max_mb',
          kind: 'megabytes',
          minimum: 1,
          maximum: 100,
          value: '20',
          source: 'jini',
        },
      ],
      history: [],
    }),
  )
  await page.goto('/reglages#documents')
  await expect(page.getByTestId('setting-value')).toHaveText('20 Mo')
  await expect(page.getByTestId('setting-edit')).toHaveCount(0)
})

const LOAN = {
  id: 'l-1',
  lender_kind: 'third_party',
  lender: 'Eve Supposée',
  mine: false,
  amount_xaf: '1000000',
  currency: 'XAF',
  amount_original: '1000000',
  granted_on: '2026-08-01',
  maturity_on: null,
  monthly_interest_rate: '1',
  conditions: null,
  rationale: 'Trésorerie',
  outstanding_xaf: '1000000',
  interest_paid_xaf: '0',
  repayments: [],
  interest_method: 'none',
  day_count: null,
  interest_due_xaf: null,
  pending_terms: null,
  can_review: false,
}

test('finance proposes an interest method, the President validates it', async ({ page }) => {
  await base(page, ['capital.read_own'])
  const calls: { url: string; body: unknown }[] = []
  let loan: Record<string, unknown> = { ...LOAN }
  let canManage = true
  await page.route('**/api/loans**', (route) => {
    if (route.request().method() === 'POST') {
      calls.push({ url: route.request().url(), body: route.request().postDataJSON() })
      return json(route, 201, { id: 't-1', status: 'pending' })
    }
    return json(route, 200, { loans: [loan], can_manage: canManage, shareholders: [] })
  })
  await page.goto('/prets')
  await page.getByTestId('loan').getByRole('button').click()
  await page.getByTestId('loan-interest-change').click()
  await choose(page, 'method', 'compound')
  await page.locator('.interest input[name=rationale]').fill('Contrat signé')
  await page.getByTestId('loan-interest-submit').click()
  await expect.poll(() => calls.length).toBe(1)
  expect(calls[0]?.body).toEqual({
    method: 'compound',
    day_count: '30_360',
    rationale: 'Contrat signé',
  })

  loan = {
    ...LOAN,
    pending_terms: {
      id: 't-1',
      method: 'compound',
      day_count: '30_360',
      rationale: 'Contrat signé',
      proposed_at: '2026-11-18T09:00:00Z',
    },
    can_review: true,
  }
  canManage = false
  await page.reload()
  await page.getByTestId('loan').getByRole('button').click()
  await expect(page.getByTestId('loan-interest-pending')).toBeVisible()
  await page.getByTestId('loan-interest-approve').click()
  await expect.poll(() => calls.at(-1)?.url).toContain('/api/loans/interest/t-1/review')
  expect(calls.at(-1)?.body).toEqual({ outcome: 'approved', reason: null })
  await noOverflow(page)
})

test('the President sets a circuit: two finance members validate every expense', async ({
  page,
}) => {
  await base(page, ['settings.read', 'settings.manage'])
  await page.route('**/api/settings', (route) => json(route, 200, { settings: [], history: [] }))
  const saved: unknown[] = []
  const expense = {
    circuit: 'expense',
    steps: [
      { pools: ['department_head', 'finance'], count: 1, above_threshold: false },
      { pools: ['president', 'finance'], count: 1, above_threshold: true },
    ],
    pools: ['department_head', 'finance', 'president', 'general_manager', 'founder'],
    is_default: true,
    has_threshold: true,
  }
  await page.route('**/api/settings/circuits', (route) => {
    if (route.request().method() === 'POST') {
      saved.push(route.request().postDataJSON())
      return json(route, 200, expense)
    }
    return json(route, 200, {
      circuits: [expense],
      pools: expense.pools,
      max_count: 3,
      max_steps: 4,
    })
  })
  await page.goto('/reglages')
  await page.locator('a[href="#validation"]').click()
  const circuit = page.getByTestId('circuit')
  await expect(circuit.getByTestId('circuit-step')).toHaveCount(2)
  await circuit.getByTestId('circuit-edit').click()
  const form = circuit.getByTestId('circuit-form')
  // Étape 1 : la finance seule, deux personnes ; on retire la seconde étape.
  const first = form.locator('fieldset').first()
  await first.getByLabel('Responsable du pôle').uncheck()
  await first.getByTestId('circuit-count').locator('input[value="2"]').check()
  await form.getByRole('button', { name: "Retirer l'étape" }).last().click()
  await form.locator('input[name=rationale]').fill('Deux regards sur chaque dépense')
  await form.getByTestId('circuit-save').click()
  await expect.poll(() => saved.length).toBe(1)
  expect(saved[0]).toMatchObject({
    circuit: 'expense',
    steps: [{ pools: ['finance'], count: 2 }],
    rationale: 'Deux regards sur chaque dépense',
  })
  await noOverflow(page)
})

test('a yes or no setting is a switch that still asks why', async ({ page }) => {
  await base(page, ['settings.read', 'settings.manage'])
  const calls: unknown[] = []
  const setting = {
    key: 'loan_interest_needs_president',
    kind: 'yes_no',
    minimum: 0,
    maximum: 1,
    value: '0',
    origin: '1',
    source: 'jini',
  }
  await page.route('**/api/settings', (route) => {
    if (route.request().method() !== 'POST')
      return json(route, 200, { settings: [setting], history: [] })
    calls.push(route.request().postDataJSON())
    setting.value = '1'
    return json(route, 200, { key: setting.key, value: '1' })
  })
  await page.goto('/reglages#finances')
  const line = page.locator(`[data-key=${setting.key}]`)
  const toggle = line.getByRole('switch')
  await expect(toggle).toHaveAttribute('aria-checked', 'false')
  await expect(line.getByTestId('setting-changed')).toBeVisible()
  // Toucher l'interrupteur ne change encore rien : il faut dire pourquoi.
  await toggle.click()
  await expect(toggle).toHaveAttribute('aria-checked', 'false')
  expect(calls).toHaveLength(0)
  await line.locator('input[name=rationale]').fill('Décidé en réunion')
  await line.getByTestId('setting-submit').click()
  await expect.poll(() => calls.length).toBe(1)
  expect(calls[0]).toEqual({ key: setting.key, value: '1', rationale: 'Décidé en réunion' })
  await expect(toggle).toHaveAttribute('aria-checked', 'true')
  await expect(line.getByTestId('setting-changed')).toHaveCount(0)
})
