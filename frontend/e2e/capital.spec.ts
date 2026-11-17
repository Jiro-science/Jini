// Parcours critique : validation d'un mouvement de capital (#84, SPEC §5.2), ordinateur et
// téléphone, API simulée. Le circuit réel (qui valide, délai, effet, répartition) est vérifié par
// les tests du backend (test_policies_capital.py, test_capital.py).
import { expect, test, type Page, type Route } from '@playwright/test'

const MOVEMENT = {
  id: 'm-1',
  type: 'subscription',
  status: 'proposed',
  shareholder_id: 's-1',
  from_shareholder_id: null,
  shares: 100,
  currency: 'XAF',
  amount_original: '1000000.00',
  amount_xaf: '1000000',
  unit_price: '10000.00',
  due_date: '2027-03-31',
  occurred_on: '2026-11-01',
  rationale: 'Souscription initiale',
  proposed_at: '2026-11-17T09:00:00Z',
  file_ids: [],
  can_validate: true,
  can_oppose: false,
  blocked: false,
  mine: false,
  verified_by_me: false,
  contested: false,
}

function view(status: string, shares: number) {
  return {
    total_shares: shares,
    positions: shares
      ? [
          {
            shareholder_id: 's-1',
            name: 'Awa Exemple',
            shares,
            percent: '100.00',
            subscribed_xaf: '1000000',
            paid_xaf: '0',
            remaining_xaf: '1000000',
            next_due: '2027-03-31',
          },
        ]
      : [],
    movements: [{ ...MOVEMENT, status, can_validate: status === 'proposed' }],
    detail: true,
    my_shareholder_id: null,
    objection_days: 7,
    history: shares ? [{ at: '2026-11-08T09:00:00Z', total_shares: shares }] : [],
  }
}

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

async function mock(page: Page) {
  let validated = false
  await page.route('**/api/me', (route) =>
    json(route, 200, {
      connected_at: '2026-11-17T09:00:00Z',
      session_expires_at: '2026-11-17T17:00:00Z',
      previous_login_at: null,
      functions: ['president'],
      capacities: [],
      permissions: ['capital.read', 'capital.read_own', 'capital.validate'],
      passkey_required: false,
      passkey_count: 2,
      second_passkey_required: false,
      bootstrap_review_pending: false,
    }),
  )
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-17T17:00:00Z' }),
  )
  await page.route('**/api/capital/reports', (route) => json(route, 200, { reports: [] }))
  await page.route('**/api/capital', (route) =>
    json(route, 200, validated ? view('validated', 0) : view('proposed', 0)),
  )
  await page.route('**/api/capital/movements/m-1/validate', (route) => {
    expect(route.request().headers()['x-csrf-token']).toBe('csrf')
    validated = true
    return json(route, 200, { id: 'm-1', status: 'validated' })
  })
}

test('charts show the distribution and the paid-up capital', async ({ page }) => {
  await mock(page)
  await page.route('**/api/capital', (route) => json(route, 200, view('effective', 100)))
  await page.goto('/capital')
  await expect(page.getByTestId('chart-distribution').locator('rect')).toHaveCount(1)
  await expect(page.getByTestId('chart-paid').locator('rect')).toHaveCount(2)
  await expect(page.getByTestId('chart-evolution').locator('circle')).toHaveCount(1)
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/capital-${test.info().project.name}.png`,
      fullPage: true,
    })
})

test('the President validates a proposed capital movement', async ({ page }) => {
  await mock(page)
  await page.goto('/capital')
  const movement = page.getByTestId('capital-movement')
  await expect(movement).toHaveAttribute('data-status', 'proposed')

  await movement.getByTestId('movement-validate').click()

  await expect(movement).toHaveAttribute('data-status', 'validated')
  await expect(movement.getByTestId('movement-validate')).toHaveCount(0)
  // Pas encore effectif : la répartition reste vide (RG-06).
  await expect(page.getByTestId('capital-position')).toHaveCount(0)
})

test('an old authentication asks to sign in again before validating', async ({ page }) => {
  await mock(page)
  await page.route('**/api/capital/movements/m-1/validate', (route) =>
    json(route, 403, { detail: { code: 'reauthentication_required', message: '…' } }),
  )
  await page.goto('/capital')
  await page.getByTestId('movement-validate').click()
  await expect(page.getByTestId('capital-error')).toBeVisible()
  await expect(page.getByTestId('capital-movement')).toHaveAttribute('data-status', 'proposed')
})

test('a shareholder confirms an effective line of their own', async ({ page }) => {
  await mock(page)
  let verified = false
  await page.route('**/api/capital', (route) => {
    const base = view('effective', 100)
    base.detail = false
    base.my_shareholder_id = 's-1' as never
    base.movements = [
      {
        ...MOVEMENT,
        status: 'effective',
        can_validate: false,
        mine: true,
        verified_by_me: verified,
      },
    ]
    return json(route, 200, base)
  })
  await page.route('**/api/capital/movements/m-1/verify', (route) => {
    verified = true
    return json(route, 200, { movement_id: 'm-1', verified_at: '2026-11-17T10:00:00Z' })
  })
  await page.goto('/capital')
  await page.getByTestId('movement-verify').click()
  await expect(page.getByTestId('movement-verified')).toBeVisible()
  await expect(page.getByTestId('movement-verify')).toHaveCount(0)
})

test('finance imports the existing register and proposes the good lines', async ({ page }) => {
  await mock(page)
  await page.route('**/api/me', (route) =>
    json(route, 200, {
      connected_at: '2026-11-17T09:00:00Z',
      session_expires_at: '2026-11-17T17:00:00Z',
      previous_login_at: null,
      functions: ['finance'],
      capacities: [],
      permissions: ['capital.read', 'capital.read_own', 'capital.propose'],
      passkey_required: false,
      passkey_count: 2,
      second_passkey_required: false,
      bootstrap_review_pending: false,
    }),
  )
  await page.route('**/api/capital/people', (route) => json(route, 200, { people: [] }))
  await page.route('**/api/files', (route) =>
    json(route, 201, {
      id: 'f-1',
      name: 'registre.xlsx',
      kind: 'xlsx',
      size_bytes: 10,
      uploaded_at: '2026-11-17T09:00:00Z',
    }),
  )
  await page.route('**/api/capital/import/preview', (route) =>
    json(route, 200, {
      problems: [],
      rows: [
        {
          line: 2,
          values: { type: 'subscription', amount_original: '1000', currency: 'XAF' },
          problems: [],
        },
        { line: 3, values: { type: null }, problems: ['Actionnaire inconnu'] },
      ],
    }),
  )
  let committed: unknown = null
  await page.route('**/api/capital/import', (route) => {
    committed = route.request().postDataJSON()
    return json(route, 201, { created: 1, blocked: 0 })
  })

  await page.goto('/capital')
  await page.getByTestId('import-input').setInputFiles({
    name: 'registre.xlsx',
    mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    buffer: Buffer.from('PK'),
  })
  await expect(page.getByTestId('import-row')).toHaveCount(2)
  await expect(page.getByTestId('import-row').nth(1)).toHaveAttribute('data-ok', 'false')
  await page.getByTestId('import-submit').click()
  await expect(page.getByTestId('import-result')).toBeVisible()
  expect(committed).toEqual({ file_id: 'f-1', lines: [2] })
})

test('finance sees the real workbook sheet by sheet, nothing imported', async ({ page }) => {
  await mock(page)
  await page.route('**/api/me', (route) =>
    json(route, 200, {
      connected_at: '2026-11-17T09:00:00Z',
      session_expires_at: '2026-11-17T17:00:00Z',
      previous_login_at: null,
      functions: ['finance'],
      capacities: [],
      permissions: ['capital.read', 'capital.read_own', 'capital.propose'],
      passkey_required: false,
      passkey_count: 2,
      second_passkey_required: false,
      bootstrap_review_pending: false,
    }),
  )
  await page.route('**/api/capital/people', (route) => json(route, 200, { people: [] }))
  await page.route('**/api/files', (route) =>
    json(route, 201, {
      id: 'f-2',
      name: 'compta.xlsx',
      kind: 'xlsx',
      size_bytes: 10,
      uploaded_at: '2026-11-17T09:00:00Z',
    }),
  )
  // Le classeur réel n'est pas un registre : l'ancienne lecture ne trouve aucune ligne.
  await page.route('**/api/capital/import/preview', (route) =>
    json(route, 200, { problems: ['Colonne « type » absente'], rows: [] }),
  )
  await page.route('**/api/capital/import/workbook/preview', (route) =>
    json(route, 200, {
      problems: [],
      tables: [
        {
          sheet: 'Feuil1',
          header_row: 7,
          kind: 'capital_contributions',
          status: 'awaiting_share_value',
          columns: ['cofondateur', 'montant a apporter', 'montant apporte', 'dette'],
          lines: [
            {
              line: 8,
              label: 'Awa Exemple',
              known: true,
              amounts: { 'montant a apporter': '438000', 'montant apporte': '632000', dette: '0' },
              texts: {},
              problems: [],
            },
            {
              line: 9,
              label: 'Gil Inventé',
              known: false,
              amounts: { 'montant a apporter': '500000', 'montant apporte': '100000', dette: '1' },
              texts: {},
              problems: ['dette différente de « à apporter » moins « apporté »'],
            },
          ],
          problems: [],
        },
        {
          sheet: 'Feuil3',
          header_row: 20,
          kind: 'investment_promises',
          status: 'promises_awaiting_prices',
          columns: ['investisseurs', 'application phase 1', 'somme totale'],
          lines: [],
          problems: ['Feuil3 : la somme de « somme totale » ne correspond pas'],
        },
        {
          sheet: 'Feuil5',
          header_row: 1,
          kind: 'other',
          status: 'ignored',
          columns: [],
          lines: [],
          problems: [],
        },
      ],
    }),
  )
  await page.goto('/capital')
  await page.getByTestId('import-input').setInputFiles({
    name: 'compta.xlsx',
    mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    buffer: Buffer.from('PK'),
  })
  await expect(page.getByTestId('workbook-table')).toHaveCount(2)
  await expect(page.getByTestId('workbook-table').first()).toHaveAttribute(
    'data-status',
    'awaiting_share_value',
  )
  await expect(page.getByTestId('workbook-line').nth(1)).toHaveAttribute('data-ok', 'false')
  await expect(page.getByTestId('workbook-unknown')).toHaveCount(1)
  await expect(page.getByTestId('workbook-table-problems')).toHaveCount(1)
  // Rien à proposer, et aucune erreur de format affichée pour un classeur reconnu.
  await expect(page.getByTestId('import-submit')).toHaveCount(0)
  await expect(page.getByRole('alert')).toHaveCount(0)
  if (process.env.JINI_SCREENSHOTS)
    await page.getByTestId('workbook-preview').screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/workbook-${test.info().project.name}.png`,
    })
})
