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
            rank: 0,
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

const CONTRIBUTIONS = {
  everyone: true,
  stages: [
    {
      key: 'f-1',
      title: 'Phase 1',
      program: 'Application TaxiPay',
      why: 'Première version',
      started_on: '2026-11-01',
      paid_xaf: '600000',
      contributions: [
        {
          shareholder_id: 's-1',
          name: 'Awa Exemple',
          rank: 0,
          shares: 100,
          promised_xaf: '1000000',
          paid_xaf: '600000',
          remaining_xaf: '400000',
          percent: '100.0',
          payments: [
            {
              id: 'm-2',
              type: 'capital_payment',
              occurred_on: '2026-11-05',
              amount_xaf: '600000',
              rationale: 'Virement reçu',
              files: 1,
            },
          ],
        },
      ],
    },
  ],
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
  await page.route('**/api/capital/contributions', (route) => json(route, 200, CONTRIBUTIONS))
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
  await expect(page.getByTestId('capital-position')).toHaveCount(1)
  await expect(page.getByTestId('capital-watch')).toContainText(
    '1 personne doit encore 1 000 000 XAF',
  )
  await expect(page.getByTestId('chart-evolution').locator('circle')).toHaveCount(1)
  await expect(page.getByTestId('chart-donut')).toContainText('100,00 %')
  await page.getByTestId('capital-position').getByRole('button').click()
  await expect(page.getByTestId('position-sheet')).toContainText('Part du capital')
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/capital-${test.info().project.name}.png`,
      fullPage: true,
    })
})

test('the evolution chart fits the screen before any late measure', async ({ page }) => {
  // Une fenêtre cachée ne reçoit pas les mesures tardives : la première doit suffire.
  await page.addInitScript(() => {
    window.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    }
  })
  await mock(page)
  await page.route('**/api/capital', (route) => json(route, 200, view('effective', 100)))
  await page.setViewportSize({ width: 390, height: 800 })
  await page.goto('/capital')
  await expect(page.getByTestId('chart-evolution')).toBeVisible()
  const over = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(over).toBe(0)
})

test('the President validates a proposed capital movement', async ({ page }) => {
  await mock(page)
  await page.goto('/capital/registre')
  const movement = page.getByTestId('capital-movement')
  await expect(movement.getByTestId('movement-status')).toHaveText('À valider')

  await movement.getByRole('button').click()
  await page.getByTestId('movement-validate').click()

  await expect(movement.getByTestId('movement-status')).toHaveText("En délai d'opposition")
  await expect(page.getByTestId('movement-validate')).toHaveCount(0)
  // Pas encore effectif : la répartition reste vide (RG-06).
  await page.goto('/capital')
  await expect(page.getByTestId('capital-position')).toHaveCount(0)
})

test('a suspended movement says who opposed it, why, and what comes next', async ({ page }) => {
  await mock(page)
  const base = view('suspended', 0)
  const refusal = { by: 'Cléo Exemple', reason: 'Prix contestable', at: '2026-11-18T09:00:00Z' }
  await page.route('**/api/capital', (route) =>
    json(route, 200, {
      ...base,
      movements: [
        { ...MOVEMENT, status: 'suspended', can_validate: false, refusal },
        {
          ...MOVEMENT,
          id: 'm-3',
          status: 'validated',
          can_validate: false,
          objection_until: '2026-11-25T09:00:00Z',
        },
      ],
    }),
  )
  await page.goto('/capital/registre')
  const sheet = page.getByTestId('movement-sheet')
  await page.getByTestId('capital-movement').first().getByRole('button').click()
  await expect(sheet).toContainText('Cléo Exemple')
  await expect(sheet).toContainText('Prix contestable')
  await expect(sheet).toContainText('Une décision du registre')
  await page.getByTestId('dialog-close').click()
  await page.getByTestId('capital-movement').nth(1).getByRole('button').click()
  await expect(sheet).toContainText("Possible jusqu'au 25 novembre")
})

test('the alerts of the dashboard share one line of text', async ({ page }) => {
  await mock(page)
  const base = view('proposed', 100)
  await page.route('**/api/capital', (route) => json(route, 200, base))
  await page.goto('/capital')
  const alerts = page.getByTestId('capital-watch').locator('a, button')
  await expect(alerts).toHaveCount(2)
  const [first, second] = await alerts.evaluateAll((all) =>
    all.map((element) => element.getBoundingClientRect().toJSON() as DOMRect),
  )
  // Côte à côte : même hauteur ; l'un sous l'autre (téléphone) : même bord.
  if (Math.abs(first!.left - second!.left) > 1) expect(first!.top).toBeCloseTo(second!.top, 0)
  expect(first!.height).toBeCloseTo(second!.height, 0)
})

test('an old authentication asks to sign in again before validating', async ({ page }) => {
  await mock(page)
  await page.route('**/api/capital/movements/m-1/validate', (route) =>
    json(route, 403, { detail: { code: 'reauthentication_required', message: '…' } }),
  )
  await page.goto('/capital/registre')
  await page.getByTestId('capital-movement').getByRole('button').click()
  await page.getByTestId('movement-validate').click()
  await expect(page.getByTestId('reconnect')).toBeVisible()
  await page.getByTestId('reconnect').getByTestId('dialog-close').click()
  await expect(page.getByTestId('movement-sheet').getByRole('alert')).toBeVisible()
  await expect(page.getByTestId('movement-status')).toHaveText('À valider')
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
  await page.goto('/capital/registre')
  await page.getByTestId('capital-movement').getByRole('button').click()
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

  await page.goto('/capital/registre')
  await page.getByTestId('register-more').click()
  await page.getByTestId('register-import').click()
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

test('finance sets the missing figures, recomputes, then imports the workbook', async ({
  page,
}) => {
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
  const table = {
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
    ],
    problems: [],
  }
  const promises = {
    sheet: 'Feuil3',
    header_row: 20,
    kind: 'investment_promises',
    status: 'promises_awaiting_prices',
    columns: ['investisseurs', 'application phase 1'],
    lines: [
      {
        line: 21,
        label: 'Carla Inventée',
        known: false,
        amounts: { 'application phase 1': '500000' },
        texts: {},
        problems: [],
      },
    ],
    problems: [],
  }
  const blockedPlan = [
    {
      sheet: 'Feuil1',
      line: 8,
      kind: 'capital_contributions',
      amount: '632000',
      excess: '194000',
      excess_choice: null,
      subscribe: [],
      promised: {},
      ready: false,
      blocking: ["valeur d'une action à saisir"],
    },
    {
      sheet: 'Feuil3',
      line: 21,
      kind: 'investment_promises',
      amount: '500000',
      excess: '0',
      excess_choice: null,
      subscribe: [],
      promised: {},
      ready: false,
      blocking: ["prix de l'action à saisir pour « application phase 1 »"],
    },
  ]
  const readyPlan = [
    {
      ...blockedPlan[0],
      excess_choice: 'additional_subscription',
      subscribe: [
        { shares: 219, unit_price: '2000', subscribed: '438000', paid: '438000' },
        { shares: 97, unit_price: '2000', subscribed: '194000', paid: '194000' },
      ],
      ready: true,
      blocking: [],
    },
    { ...blockedPlan[1], promised: { 'application phase 1': 500 }, ready: true, blocking: [] },
  ]
  const sent: unknown[] = []
  await page.route('**/api/capital/import/workbook/preview', (route) => {
    const body = route.request().postDataJSON() as { settings?: unknown }
    if (body.settings) sent.push(body.settings)
    return json(route, 200, {
      tables: [table, promises],
      problems: [],
      phases: ['application phase 1'],
      plan: body.settings ? readyPlan : blockedPlan,
      already_imported: false,
    })
  })
  let committed: unknown = null
  await page.route('**/api/capital/import/workbook', (route) => {
    committed = route.request().postDataJSON()
    return json(route, 201, { import_id: 'i-1', movements: 4, blocked: 0, kept: 2 })
  })

  await page.goto('/capital/registre')
  await page.getByTestId('register-more').click()
  await page.getByTestId('register-import').click()
  await page.getByTestId('import-input').setInputFiles({
    name: 'compta.xlsx',
    mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    buffer: Buffer.from('PK'),
  })
  await expect(page.getByTestId('workbook-table')).toHaveCount(2)
  await expect(page.getByTestId('workbook-commit')).toBeDisabled()
  await expect(page.getByTestId('workbook-unknown')).toHaveCount(1)
  // Aucune erreur de format de l'ancien import pour un classeur reconnu.
  await expect(page.getByTestId('capital-error')).toHaveCount(0)

  await page.locator('input[name=share_value]').fill('2 000')
  await page.getByTestId('workbook-phase-price').fill('1000')
  await page.locator('input[name=occurred_on]').fill('2025-11-01')
  const excess = page.getByTestId('workbook-excess')
  await excess.locator('input[value=additional_subscription]').check()
  await excess.getByRole('textbox', { name: 'Pourquoi' }).fill('Décidé en assemblée')
  await page.getByTestId('workbook-recompute').click()
  await expect(page.getByTestId('workbook-commit')).toBeEnabled()
  expect(sent.at(-1)).toEqual({
    share_value: '2000',
    phase_prices: { 'application phase 1': '1000' },
    occurred_on: '2025-11-01',
    excess: [
      {
        sheet: 'Feuil1',
        line: 8,
        choice: 'additional_subscription',
        rationale: 'Décidé en assemblée',
      },
    ],
  })
  await expect(page.getByTestId('workbook-line').first()).toContainText('219 actions')
  // Sur téléphone, la page ne défile pas en largeur (seuls les tableaux défilent).
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow).toBeLessThanOrEqual(0)
  if (process.env.JINI_SCREENSHOTS)
    await page.getByTestId('workbook-preview').screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/workbook-${test.info().project.name}.png`,
    })
  await page.locator('input[name=import_rationale]').fill('Reprise du classeur COMPTA')
  await page.getByTestId('workbook-commit').click()
  await expect(page.getByTestId('import-result')).toContainText('4 mouvement(s)')
  expect(committed).toMatchObject({ file_id: 'f-2', rationale: 'Reprise du classeur COMPTA' })
})

test('who contributed what, phase by phase, with its proof', async ({ page }) => {
  await mock(page)
  await page.route('**/api/capital/movements/m-2/files', (route) =>
    json(route, 200, {
      files: [
        {
          id: 'file-1',
          name: 'avis.pdf',
          kind: 'pdf',
          size_bytes: 1200,
          confidentiality: 'internal',
          uploaded_at: '2026-11-05T09:00:00Z',
        },
      ],
    }),
  )
  await page.goto('/capital')
  const stage = page.getByTestId('contribution-stage')
  await expect(stage).toContainText('Phase 1')
  await stage.getByTestId('stage-toggle').click()
  await expect(stage).toContainText('reste 400 000 XAF à verser')
  await stage.getByTestId('contribution').getByRole('button').click()
  await expect(page.getByTestId('payment')).toContainText('Virement reçu')
  await expect(page.getByTestId('receipt-open')).toContainText('avis.pdf')
})

test('with many shareholders, the page stays short: groups, search and more', async ({ page }) => {
  await mock(page)
  await page.route('**/api/capital', (route) => {
    const base = view('effective', 100)
    const one = base.positions[0]
    base.positions = Array.from({ length: 20 }, (_, i) => ({
      ...one,
      shareholder_id: `s-${i}`,
      name: `Associé ${String(i + 1).padStart(2, '0')}`,
      rank: i,
      shares: 5,
      percent: '5.00',
    })) as never
    return json(route, 200, base)
  })
  await page.goto('/capital')
  await expect(page.getByTestId('chart-donut')).toContainText('13 autres actionnaires')
  await expect(page.getByTestId('capital-position')).toHaveCount(8)
  await page.getByRole('button', { name: 'Voir plus (12)' }).click()
  await expect(page.getByTestId('capital-position')).toHaveCount(16)
  await page.getByPlaceholder('Chercher un actionnaire').fill('associe 17')
  await expect(page.getByTestId('capital-position')).toHaveCount(1)
})

test('a filled price fixes the amount of a movement, and the date is never in the future', async ({
  page,
}) => {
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
  await page.route('**/api/capital/people', (route) =>
    json(route, 200, {
      people: [
        { user_id: 'u-1', name: 'Awa Exemple', shareholder_id: 's-1', kind: 'founder' },
        { user_id: 'u-2', name: 'Bilal Exemple', shareholder_id: 's-2', kind: null },
      ],
    }),
  )
  await page.route('**/api/capital/programs', (route) =>
    json(route, 200, {
      programs: [],
      can_manage: false,
      rounds: [
        {
          id: 'r-1',
          name: 'Phase 2',
          decision_title: 'Prix',
          program_id: null,
          phase_id: null,
          reference_price: '12000.00',
          founder_price: '5000.00',
          valuation_xaf: null,
          opened_on: '2026-11-01',
          rationale: 'Essai',
        },
      ],
    }),
  )
  const sent: Record<string, unknown>[] = []
  await page.route('**/api/capital/movements', (route) => {
    sent.push(route.request().postDataJSON() as Record<string, unknown>)
    return json(route, 422, {
      detail: { code: 'movement_in_future', message: 'Date du futur refusée.' },
    })
  })
  await page.goto('/capital/registre')
  await page.getByTestId('movement-new').click()
  const form = page.getByTestId('movement-propose')
  const amount = form.locator('input[name=amount_original]')
  const price = form.locator('input[name=unit_price]')

  // Sans prix : le montant se saisit.
  await amount.fill('5')
  await expect(amount).toBeEditable()
  // Avec un prix : il est calculé, au centime exact.
  await form.locator('input[name=shares]').fill('7')
  await price.fill('1000,1')
  await expect(amount).toHaveValue(/^7\s000,7$/)
  await expect(amount).not.toBeEditable()
  // Le prix effacé : le montant saisi revient.
  await price.fill('')
  await expect(amount).toHaveValue('5')
  // Une levée donne le prix : celui des fondateurs pour l'une, « tous » pour l'autre.
  await form.locator('select[name=funding_round_id]').selectOption('r-1')
  await form.locator('select[name=shareholder_id]').selectOption('s-1')
  await expect(amount).toHaveValue(/^35\s000$/)
  await form.locator('select[name=shareholder_id]').selectOption('s-2')
  await expect(amount).toHaveValue(/^84\s000$/)
  await expect(price).not.toBeEditable()

  await expect(form.locator('input[name=occurred_on]')).toHaveAttribute('max', /^\d{4}-\d\d-\d\d$/)
  await form.locator('[name=rationale]').fill('Essai')
  await page.getByTestId('movement-submit').click()
  await expect(page.getByRole('dialog').getByText('Date du futur refusée.')).toBeVisible()
  // Dit une fois, dans la fenêtre : pas aussi sur la page derrière.
  await expect(page.getByTestId('capital-error')).toBeHidden()
  expect(sent[0]).toMatchObject({ unit_price: '12000', amount_original: '84000', currency: 'XAF' })
})
