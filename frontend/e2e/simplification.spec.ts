// Simplification du quotidien (#243, ADR-0062), API simulée : décider une dépense sans ouvrir sa
// fiche, en valider plusieurs, réglages rares repliés, écrans de l'administrateur technique. Les
// règles sont vérifiées par test_expenses.py, test_policies_expenses.py et test_tech_admin.py.
import { expect, test, type Page, type Route } from '@playwright/test'
import { of } from '../src/format.ts'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

type Call = { path: string; body: unknown }

async function signIn(page: Page, permissions: string[]): Promise<Call[]> {
  const calls: Call[] = []
  await page.route('**/api/**', (route) => {
    const request = route.request()
    if (request.method() === 'POST')
      calls.push({ path: new URL(request.url()).pathname, body: request.postDataJSON() })
    return json(route, 200, {})
  })
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2030-11-17T17:00:00Z' }),
  )
  await page.route('**/api/me', (route) =>
    json(route, 200, {
      user_id: 'u-1',
      given_name: 'Awa',
      family_name: 'Essai',
      connected_at: '2026-11-18T08:00:00Z',
      session_expires_at: '2026-11-18T20:00:00Z',
      previous_login_at: null,
      functions: [],
      capacities: [],
      permissions: ['own_account.read', ...permissions],
      passkey_count: 2,
      passkey_required: false,
      second_passkey_required: false,
      bootstrap_review_pending: false,
    }),
  )
  await page.route('**/api/todo', (route) =>
    json(route, 200, { tasks: [], dashboard: { my_shares: 0, total_shares: 0 } }),
  )
  return calls
}

async function noOverflow(page: Page) {
  const wide = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(wide).toBeLessThanOrEqual(0)
}

/** Captures demandées par `JINI_SCREENSHOTS`, en clair et en sombre. */
async function shot(page: Page, name: string) {
  if (!process.env.JINI_SCREENSHOTS) return
  for (const theme of ['dark', 'light'] as const) {
    await page.emulateMedia({ colorScheme: theme })
    // Le temps du fondu entre les deux.
    await page.waitForTimeout(400)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/${name}-${theme}-${test.info().project.name}.png`,
    })
  }
}

const FIRST = '11111111-1111-4111-8111-111111111111'
const SECOND = '22222222-2222-4222-8222-222222222222'
const THIRD = '33333333-3333-4333-8333-333333333333'

function task(id: string, description: string, files = 1) {
  return {
    kind: 'expense_validate',
    path: '/expenses',
    resource_id: id,
    due_at: null,
    expense: {
      description,
      author: 'Eli Employé',
      department: 'Opérations',
      amount_xaf: '25000',
      files,
    },
  }
}

/** Les tâches telles que le serveur les relit : une dépense décidée n'y est plus. */
async function tasks(page: Page, calls: Call[]) {
  const all = [
    task(FIRST, 'Taxi client'),
    task(SECOND, 'Carburant', 0),
    { kind: 'capital_validate', path: '/capital', resource_id: 'm-1', due_at: null },
  ]
  await page.route('**/api/todo', (route) =>
    json(route, 200, {
      tasks: all.filter((t) => !calls.some((c) => c.path.includes(`/${t.resource_id}/`))),
      dashboard: { my_shares: 0, total_shares: 0 },
    }),
  )
}

test('an expense is decided from the home page, the rest only opens', async ({ page }) => {
  const calls = await signIn(page, ['expenses.read', 'expenses.validate', 'capital.read'])
  await tasks(page, calls)
  await page.goto('/')
  const lines = page.getByTestId('todo-task')
  await expect(lines).toHaveCount(3)
  await expect(lines.first()).toContainText('Eli Employé, Opérations')
  await expect(lines.first()).toContainText('25')
  await expect(lines.nth(1)).toContainText('Sans justificatif')
  // Le capital se lit avant de se décider (RG-22).
  await expect(lines.last().getByRole('button')).toHaveCount(0)
  await noOverflow(page)
  await shot(page, 'a-faire')

  await lines.first().getByTestId('decide-approve').click()
  await expect(lines.first().getByTestId('decide-outcome')).toHaveText('Validée')
  // La ligne reste : la suivante ne vient pas se placer sous le doigt.
  await expect(lines).toHaveCount(3)
  await expect(lines.first().getByTestId('decide-approve')).toHaveCount(0)
  await expect(lines.nth(1)).toContainText('Carburant')

  // Refuser demande toujours pourquoi (RG-11).
  await lines.nth(1).getByTestId('decide-reject').click()
  await lines.nth(1).getByTestId('decide-reject-confirm').click()
  expect(calls.some((c) => c.path.endsWith('/reject'))).toBe(false)
  await lines.nth(1).locator('input[name=reason]').fill('Reçu illisible')
  await lines.nth(1).getByTestId('decide-reject-confirm').click()
  await expect(lines.nth(1).getByTestId('decide-outcome')).toHaveText('Refusée')
  expect(calls.map((c) => c.path)).toEqual([
    `/api/expenses/${FIRST}/approve`,
    `/api/expenses/${SECOND}/reject`,
  ])
  expect(calls[1]?.body).toEqual({ reason: 'Reçu illisible' })
})

test('the bell decides without leaving the page, and its links close it', async ({ page }) => {
  const calls = await signIn(page, ['expenses.read', 'expenses.validate'])
  await tasks(page, calls)
  await page.goto('/account')
  await page.getByTestId('task-bell').click()
  const panel = page.getByTestId('bell-panel')
  await panel.getByTestId('decide-approve').first().click()
  await expect(panel.getByTestId('decide-outcome')).toHaveText('Validée')
  await expect(page).toHaveURL(/\/account$/)
  await expect(page.getByTestId('task-bell')).toContainText('2')
  await shot(page, 'cloche')
  await panel.getByTestId('decide-open').nth(1).click()
  await expect(page).toHaveURL(new RegExp(`/expenses#${SECOND}$`))
  await expect(panel).toHaveCount(0)
})

test('a refused decision is said on its line', async ({ page }) => {
  const calls = await signIn(page, ['expenses.read', 'expenses.validate'])
  await tasks(page, [])
  await page.route('**/approve', (route) =>
    json(route, 403, {
      detail: { code: 'expense_approved_refused', message: 'Réservée au valideur attendu' },
    }),
  )
  await page.goto('/')
  await page.getByTestId('decide-approve').first().click()
  await expect(page.getByTestId('todo-task').first().getByRole('alert')).toBeVisible()
  await expect(page.getByTestId('decide-approve').first()).toBeEnabled()
  expect(calls).toEqual([])
})

function expense(id: string, description: string, more: object = {}) {
  return {
    id,
    department: 'Opérations',
    category: 'Transport',
    amount_original: '25000.00',
    currency: 'XAF',
    amount_xaf: '25000',
    initial_xaf: null,
    spent_on: '2026-11-10',
    due_on: null,
    description,
    rationale: 'Rendez-vous client',
    paid_by: 'company',
    author: 'Eli Employé',
    mine: false,
    submitted_at: '2026-11-10T09:00:00Z',
    status: 'submitted',
    files: 1,
    rejection_reason: null,
    can_decide: true,
    can_group: true,
    payment_status: null,
    paid_on: null,
    cancel_reason: null,
    can_withdraw: false,
    can_settle: false,
    corrections: [],
    can_correct: false,
    ...more,
  }
}

test('several expenses are validated at once after a summary', async ({ page }) => {
  await signIn(page, ['expenses.read', 'expenses.validate'])
  const sent: unknown[] = []
  await page.route('**/api/expenses', (route) =>
    json(route, 200, {
      expenses: [
        expense(FIRST, 'Taxi client'),
        expense(SECOND, 'Carburant'),
        expense(THIRD, 'Loyer', { amount_xaf: '2000000', can_group: false }),
      ],
      categories: [],
      departments: [],
      can_manage_categories: false,
    }),
  )
  await page.route('**/api/expenses/approvals', (route) => {
    sent.push(route.request().postDataJSON())
    return json(route, 200, {
      approved: [FIRST],
      refused: [{ id: SECOND, reason: "Cette dépense n'attend plus de validation" }],
    })
  })
  await page.goto('/expenses')
  // Au-dessus du seuil : pas de case, elle se valide seule.
  await expect(page.getByTestId('expense-pick').filter({ visible: true })).toHaveCount(2)
  await expect(page.getByTestId('selection-approve')).toBeDisabled()
  await page.getByTestId('selection-all').click()
  await expect(page.getByTestId('selection-approve')).toContainText('(2)')
  await shot(page, 'selection')
  await page.getByTestId('selection-approve').click()
  const recap = page.getByTestId('selection-recap')
  await expect(recap.getByRole('listitem')).toHaveCount(2)
  await expect(recap.getByTestId('selection-total')).toContainText(/50\s000/)
  await noOverflow(page)
  await shot(page, 'selection-resume')
  await page.getByTestId('selection-confirm').click()
  await expect(page.getByTestId('selection-refused')).toContainText('Carburant')
  await expect(page.getByTestId('selection-refused')).toContainText("n'attend plus")
  expect(sent).toEqual([{ expense_ids: [FIRST, SECOND] }])
})

const setting = (key: string, kind: string, value: string) => ({
  key,
  kind,
  minimum: 1,
  maximum: 100,
  value,
  origin: value,
  source: 'config',
})

test('rare settings are folded, and still found', async ({ page }) => {
  await signIn(page, ['settings.read', 'settings.manage', 'capital.read'])
  await page.route('**/api/settings', (route) =>
    json(route, 200, {
      settings: [
        setting('expense_receipt_author_days', 'days', '3'),
        setting('signature_max_days', 'days', '30'),
      ],
      history: [],
    }),
  )
  await page.goto('/reglages')
  const advanced = page.getByTestId('settings-advanced')
  const signature = page.locator('a[href="#signature"]')
  await expect(advanced).toBeVisible()
  await expect(signature).toBeHidden()
  await shot(page, 'reglages')
  await advanced.locator('summary').click()
  await expect(advanced.locator('a[href="/statuts"]')).toBeVisible()
  await signature.click()
  await expect(page.locator('[data-key=signature_max_days]')).toBeVisible()
  // Un ancien lien vers un sujet disparu montre la liste et le premier sujet, jamais du vide.
  await page.goto('/reglages#disparu')
  await expect(page.locator('a[href="#depenses"]')).toBeVisible()
  if (test.info().project.name === 'ordinateur')
    await expect(page.locator('[data-key=expense_receipt_author_days]')).toBeVisible()
  // La recherche trouve aussi un réglage replié.
  await page.goto('/reglages')
  await page.getByTestId('settings-search').fill('durée maximale')
  await expect(page.locator('[data-key=signature_max_days]')).toBeVisible()
})

test('the technical administrator sees only the technical settings', async ({ page }) => {
  await signIn(page, ['settings.technical'])
  const asked: string[] = []
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname
    if (path.startsWith('/api/settings')) asked.push(`${request.method()} ${path}`)
  })
  await page.route('**/api/settings/technical', (route) =>
    json(route, 200, {
      settings: [
        setting('file_max_mb', 'megabytes', '20'),
        setting('signup_link_days', 'days', '7'),
        setting('messaging_teams_created', 'count', '20'),
        setting('messaging_channels_created', 'count', '100'),
      ],
      history: [],
    }),
  )
  await page.goto('/reglages')
  await expect(page.getByTestId('setting')).toHaveCount(4)
  await expect(page.getByTestId('settings-advanced')).toBeHidden()
  await noOverflow(page)
  await shot(page, 'reglages-techniques')
  const size = page.locator('[data-key=file_max_mb]')
  await size.getByTestId('setting-edit').click()
  await size.locator('input[name=value]').fill('25')
  await size.locator('input[name=rationale]').fill('Photos plus lourdes')
  await size.getByTestId('setting-submit').click()
  await expect.poll(() => asked).toContain('POST /api/settings/technical')
  expect(asked.every((a) => a.endsWith('/technical'))).toBe(true)
})

test('the technical administrator helps accounts and keeps teams', async ({ page }) => {
  const calls = await signIn(page, [
    'directory.read',
    'employees.register',
    'accounts.support',
    'messaging.teams_administer',
  ])
  await page.route('**/api/directory', (route) => json(route, 200, { people: [] }))
  await page.route('**/api/departments', (route) => json(route, 200, { departments: [] }))
  await page.route('**/api/people/accounts', (route) =>
    json(route, 200, {
      accounts: [
        {
          user_id: 'a-1',
          name: 'Noé Inventé',
          status: 'active',
          last_login_at: null,
          passkey_count: null,
          invitation_pending: true,
          movable_from: 'd-1',
        },
        {
          user_id: 'a-2',
          name: 'Rita Fictive',
          status: 'active',
          last_login_at: '2026-12-01T08:00:00Z',
          passkey_count: 2,
          invitation_pending: false,
          movable_from: null,
        },
      ],
      departments: [
        { id: 'd-1', name: 'Opérations' },
        { id: 'd-2', name: 'Technique' },
      ],
    }),
  )
  await page.route('**/api/messaging/administration/teams', (route) =>
    json(route, 200, {
      teams: [{ id: 't-1', name: 'Dépôt', closed: false, members: [{ id: 'a-2', owner: true }] }],
      people: [
        { id: 'a-1', name: 'Noé Inventé' },
        { id: 'a-2', name: 'Rita Fictive' },
        { id: 'u-1', name: 'Awa Essai' },
      ],
    }),
  )
  await page.goto('/directory')
  await expect(page.getByTestId('account-line')).toHaveCount(2)
  await noOverflow(page)
  // Un compte déjà utilisé : rien à faire ici, et rien d'autre que son état technique.
  await page.getByTestId('account-line').last().getByRole('button').click()
  const sheet = page.getByTestId('account-sheet')
  await expect(sheet).toContainText('Dernière connexion')
  await expect(page.getByTestId('account-invite')).toHaveCount(0)
  await expect(page.getByTestId('account-move')).toHaveCount(0)
  await page.keyboard.press('Escape')

  await page.getByTestId('account-line').first().getByRole('button').click()
  await page.getByTestId('account-invite').click()
  await expect(page.getByTestId('account-invite')).toBeDisabled()
  await page.getByTestId('account-move').click()
  await page.locator('select[name=department]').selectOption('d-2')
  await page.getByTestId('move-form').locator('button.button:not(.secondary)').click()
  await expect(page.getByTestId('move-form')).toHaveCount(0)
  await shot(page, 'compte')
  await page.keyboard.press('Escape')

  await page.getByTestId('kept-team').getByRole('button').click()
  const added = page.getByTestId('kept-add-form').locator('select')
  // Lui-même n'est pas proposé.
  await expect(added.locator('option')).toHaveCount(2)
  await added.selectOption('a-1')
  await page.getByTestId('kept-add-form').getByRole('button').click()
  await shot(page, 'equipe')
  await expect
    .poll(() => calls)
    .toEqual([
      { path: '/api/people/a-1/invitation', body: {} },
      { path: '/api/people/a-1/department', body: { department_id: 'd-2' } },
      { path: '/api/messaging/administration/teams/t-1/members', body: { person_id: 'a-1' } },
    ])
})

test('« de » gives way before a vowel', () => {
  expect(['Arnaud', 'Élodie', 'Hortense', 'avril', 'août 2026'].map(of)).toEqual([
    "d'Arnaud",
    "d'Élodie",
    "d'Hortense",
    "d'avril",
    "d'août 2026",
  ])
  expect(['Rachelle', 'Yannick', 'mai'].map(of)).toEqual(['de Rachelle', 'de Yannick', 'de mai'])
})
