// Paramètres statutaires et dividendes, API simulée : la finance définit une valeur liée à une
// décision ; la distribution reste bloquée sans réserve légale, puis se calcule et se propose.
// Les règles (circuit, minimum légal, répartition exacte) sont vérifiées par les tests backend.
import { expect, test, type Page, type Route } from '@playwright/test'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const DECISION = { id: 'd-1', title: 'Assemblée annuelle', decided_on: '2026-11-10' }

function parameter(key: string, kind: string, value: string | null, choices: string[] = []) {
  return {
    key,
    kind,
    choices,
    suggestion: null,
    value,
    since: value ? '2026-11-17T10:00:00Z' : null,
  }
}

async function session(page: Page) {
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-17T17:00:00Z' }),
  )
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow).toBeLessThanOrEqual(0)
}

test('finance defines the legal reserve rate with its decision', async ({ page }) => {
  await session(page)
  const calls: { url: string; body: unknown }[] = []
  await page.route('**/api/statutes**', (route) => {
    if (route.request().method() === 'POST') {
      calls.push({ url: route.request().url(), body: route.request().postDataJSON() })
      return json(route, 201, { id: 'c-1', status: 'proposed' })
    }
    return json(route, 200, {
      parameters: [
        parameter('legal_reserve_rate', 'percent', null),
        parameter('dividend_rule', 'choice', 'pro_rata_shares', [
          'pro_rata_shares',
          'pro_rata_paid_capital',
        ]),
      ],
      changes: [],
      can_propose: true,
      decisions: [DECISION],
    })
  })
  await page.goto('/statuts')
  const reserve = page.locator('[data-key=legal_reserve_rate]')
  await expect(reserve.getByTestId('parameter-undefined')).toBeVisible()
  await expect(page.locator('[data-key=dividend_rule]').getByTestId('parameter-value')).toHaveText(
    'Au prorata des actions',
  )
  await reserve.getByTestId('parameter-propose').click()
  await page.locator('input[name=value]').fill('10')
  await page.locator('input[name=rationale]').fill('Article 32 des statuts')
  await page.getByTestId('parameter-submit').click()
  await expect.poll(() => calls.length).toBe(1)
  expect(calls[0]?.body).toEqual({
    key: 'legal_reserve_rate',
    value: '10',
    decision_id: 'd-1',
    rationale: 'Article 32 des statuts',
  })
  await noOverflow(page)
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/statutes-${test.info().project.name}.png`,
      fullPage: true,
    })
})

const BLANK = { reserve_rate: null, reserve_cap: null, rule: null }

test('no distribution while the legal reserve is undefined', async ({ page }) => {
  await session(page)
  await page.route('**/api/dividends**', (route) =>
    json(route, 200, {
      distributions: [],
      detail: true,
      can_propose: true,
      statutes: { ...BLANK, missing: ['legal_reserve_rate', 'legal_reserve_cap'] },
      decisions: [DECISION],
      reserve_before_xaf: '0',
    }),
  )
  await page.goto('/dividendes')
  await expect(page.getByTestId('dividend-blocked')).toBeVisible()
  await expect(page.getByTestId('dividend-form')).toHaveCount(0)
})

test('finance computes then proposes a distribution', async ({ page }) => {
  await session(page)
  const calls: { url: string; body: unknown }[] = []
  const lines = [
    { shareholder_id: 's-1', name: 'Ada Fictive', weight: 700, amount_xaf: '3500000' },
    { shareholder_id: 's-2', name: 'Eli Fictif', weight: 300, amount_xaf: '1500000' },
  ]
  await page.route('**/api/dividends**', (route) => {
    const url = route.request().url()
    if (route.request().method() === 'POST') {
      calls.push({ url, body: route.request().postDataJSON() })
      if (url.endsWith('/preview'))
        return json(route, 200, {
          allowed: true,
          reason: null,
          missing: [],
          share_capital_xaf: '10000000',
          reserve_before_xaf: '0',
          minimum_reserve_xaf: '1000000',
          distributable_xaf: '9000000',
          nearest_exact_xaf: null,
          lines,
        })
      return json(route, 201, { id: 'v-1', status: 'proposed' })
    }
    return json(route, 200, {
      distributions: [],
      detail: true,
      can_propose: true,
      statutes: { reserve_rate: '10', reserve_cap: '20', rule: 'pro_rata_shares', missing: [] },
      decisions: [DECISION],
      reserve_before_xaf: '0',
    })
  })
  await page.goto('/dividendes')
  await expect(page.getByTestId('dividend-rules')).toBeVisible()
  await page.getByTestId('dividend-new').click()
  const form = page.getByTestId('dividend-form')
  await form.locator('input[name=profit]').fill('10 000 000')
  await form.locator('input[name=allocation]').fill('1000000')
  await form.locator('input[name=amount]').fill('5000000')
  await page.getByTestId('dividend-compute').click()
  await expect(page.getByTestId('dividend-line')).toHaveCount(2)
  await page.getByTestId('dividend-submit').click()
  await expect.poll(() => calls.at(-1)?.url).toMatch(/\/api\/dividends$/)
  expect(calls.at(-1)?.body).toMatchObject({
    decision_id: 'd-1',
    profit_xaf: '10000000',
    reserve_allocation_xaf: '1000000',
    amount_xaf: '5000000',
    share_capital_xaf: '10000000',
  })
  await noOverflow(page)
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/dividends-${test.info().project.name}.png`,
      fullPage: true,
    })
})

test('an associate sees only their own effective dividend', async ({ page }) => {
  await session(page)
  await page.route('**/api/dividends**', (route) =>
    json(route, 200, {
      distributions: [
        {
          id: 'v-1',
          decision_title: 'Assemblée annuelle',
          decided_on: '2026-11-10',
          fiscal_year: 2026,
          profit_xaf: '10000000',
          reserve_allocation_xaf: '1000000',
          amount_xaf: '5000000',
          rule: 'pro_rata_shares',
          status: 'effective',
          lines: [
            { shareholder_id: 's-2', name: 'Eli Fictif', weight: 300, amount_xaf: '1500000' },
          ],
          can_validate: false,
          can_oppose: false,
        },
      ],
      detail: false,
      can_propose: false,
      statutes: null,
      decisions: [],
      reserve_before_xaf: null,
    }),
  )
  await page.goto('/dividendes')
  await page.getByTestId('distribution').getByRole('button').click()
  await expect(page.getByTestId('dividend-line')).toHaveCount(1)
  await expect(page.getByTestId('dividend-form')).toHaveCount(0)
  await expect(page.getByTestId('distribution-validate')).toHaveCount(0)
})

test('finance corrects an effective distribution, prefilled, with a reason', async ({ page }) => {
  await session(page)
  const calls: unknown[] = []
  const wrong = {
    id: 'v-1',
    decision_title: 'Assemblée annuelle',
    decided_on: '2026-11-10',
    fiscal_year: 2026,
    profit_xaf: '10000000',
    reserve_allocation_xaf: '1000000',
    amount_xaf: '5000000',
    rule: 'pro_rata_shares',
    status: 'effective',
    lines: [],
    can_validate: false,
    can_oppose: false,
    correction_reason: null,
    can_correct: true,
    proposal: {
      decision_id: 'd-1',
      retained_xaf: '0',
      share_capital_xaf: '10000000',
      reserve_before_xaf: '0',
    },
  }
  await page.route('**/api/dividends**', (route) => {
    if (route.request().method() === 'POST') {
      calls.push(route.request().postDataJSON())
      return json(route, 200, {
        allowed: true,
        reason: null,
        missing: [],
        share_capital_xaf: '10000000',
        reserve_before_xaf: '0',
        minimum_reserve_xaf: '1000000',
        distributable_xaf: '9000000',
        nearest_exact_xaf: null,
        lines: [],
      })
    }
    return json(route, 200, {
      distributions: [
        wrong,
        { ...wrong, id: 'v-0', status: 'corrected', can_correct: false, proposal: null },
      ],
      detail: true,
      can_propose: true,
      statutes: { reserve_rate: '10', reserve_cap: '20', rule: 'pro_rata_shares', missing: [] },
      decisions: [DECISION],
      reserve_before_xaf: '1000000',
    })
  })
  await page.goto('/dividendes')
  await page.getByTestId('distribution').first().getByRole('button').click()
  await page.getByTestId('dividend-correct').click()
  const form = page.getByTestId('dividend-form')
  await form.locator('input[name=correction_reason]').fill('Montant mal recopié')
  await form.locator('input[name=amount]').fill('4000000')
  await page.getByTestId('dividend-compute').click()
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      animations: 'disabled',
      path: `${process.env.JINI_SCREENSHOTS}/dividend-correct-${test.info().project.name}.png`,
    })
  await page.getByTestId('dividend-submit').click()
  await expect.poll(() => calls.length).toBe(2)
  expect(calls[1]).toMatchObject({
    decision_id: 'd-1',
    fiscal_year: 2026,
    amount_xaf: '4000000',
    reserve_before_xaf: '0',
    corrects_id: 'v-1',
    correction_reason: 'Montant mal recopié',
  })
})
