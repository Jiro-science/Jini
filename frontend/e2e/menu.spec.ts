// Menu latéral (SPEC §4.8, ADR-0047), API simulée : rubriques selon les droits, compteur de
// tâches, prénom, menu dépliable sur téléphone.
import { expect, test, type Page, type Route } from '@playwright/test'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const EMPLOYEE = ['own_account.read', 'directory.read', 'expenses.read', 'files.read_own']
const FOUNDER = [
  ...EMPLOYEE,
  'capital.read_own',
  'capital.read',
  'objectives.use',
  'signatures.use',
  'vault.use',
  'decisions.read',
]

async function signIn(page: Page, permissions: string[], givenName?: string, employed = false) {
  await page.route('**/api/me', (route) =>
    json(route, 200, {
      given_name: givenName ?? null,
      employed,
      connected_at: '2026-12-18T08:00:00Z',
      session_expires_at: '2026-12-18T20:00:00Z',
      previous_login_at: null,
      functions: ['employee'],
      capacities: [],
      permissions,
      passkey_required: false,
      passkey_count: 2,
      second_passkey_required: false,
      bootstrap_review_pending: false,
    }),
  )
  await page.route('**/api/todo', (route) =>
    json(route, 200, {
      tasks: [
        { kind: 'expense_validate', path: '/expenses', resource_id: 'e-1', due_at: null },
        { kind: 'expense_validate', path: '/expenses', resource_id: 'e-2', due_at: null },
      ],
      dashboard: { my_shares: 0, total_shares: 0 },
    }),
  )
  await page.route('**/api/expenses', (route) =>
    json(route, 200, {
      expenses: [],
      categories: [],
      departments: [],
      can_manage_categories: false,
    }),
  )
}

async function openMenu(page: Page) {
  const toggle = page.getByTestId('menu-toggle')
  if (await toggle.isVisible()) await toggle.click()
}

test('a short menu has direct links and hides what is not allowed', async ({ page }) => {
  await signIn(page, EMPLOYEE)
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Bonjour')
  await expect(page.getByText('2 choses attendent votre réponse.')).toBeVisible()
  await expect(page.getByTestId('task-bell')).toContainText('2')
  await openMenu(page)
  await expect(page.getByTestId('nav-menu-expenses')).toBeVisible()
  await expect(page.getByTestId('nav-menu-directory')).toBeVisible()
  await expect(page.getByTestId('nav-menu-capital')).toHaveCount(0)
  await expect(page.getByTestId('nav-menu-settings')).toHaveCount(0)
})

test('a long menu opens the section of the page, then one section at a time', async ({ page }) => {
  await signIn(page, FOUNDER)
  await page.goto('/expenses')
  await openMenu(page)
  await expect(page.getByTestId('nav-menu-expenses')).toHaveAttribute('aria-current', 'page')
  await expect(page.getByTestId('nav-menu-expenses')).toContainText('2')
  await expect(page.getByTestId('nav-menu-decisions')).toBeHidden()
  await page.getByRole('button', { name: "Vie de l'entreprise" }).click()
  await expect(page.getByTestId('nav-menu-decisions')).toBeVisible()
  await page.getByRole('button', { name: 'Capital' }).click()
  await expect(page.getByTestId('nav-menu-decisions')).toBeHidden()
})

test('the home page greets by first name and shows only the allowed figures', async ({ page }) => {
  let reportAsked = false
  await page.route('**/api/monthly-report**', (route) => {
    reportAsked = true
    return json(route, 403, { detail: 'x' })
  })
  await signIn(page, EMPLOYEE, 'Awa')
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Bonjour, Awa')
  await expect(page.getByTestId('api-status')).toHaveAttribute('data-status', /up|down/)
  await expect(page.getByTestId('home-chart')).toHaveCount(0)
  expect(reportAsked).toBe(false)
})

test('tasks of the same kind share one line of the home page', async ({ page }) => {
  await signIn(page, EMPLOYEE)
  await page.goto('/')
  await expect(page.getByTestId('todo-task')).toHaveCount(1)
  await expect(page.getByTestId('todo-task')).toContainText('2 dépenses attendent votre validation')
})

test('what is typed survives the late answer about the session', async ({ page }) => {
  let answer = () => {}
  const held = new Promise<void>((resolve) => (answer = resolve))
  await page.route('**/api/me', async (route) => {
    await held
    await json(route, 401, { detail: 'x' })
  })
  await page.goto('/verifier')
  await page.getByTestId('verify-code').fill('ABCD-EFGH')
  answer()
  await expect(page.getByTestId('menu-toggle')).toHaveCount(0)
  await expect(page.getByTestId('verify-code')).toHaveValue('ABCD-EFGH')
})

test('the menu search finds pages and settings, only those allowed', async ({ page }) => {
  const open = async (permissions: string[]) => {
    await signIn(page, permissions)
    await page.goto('/')
    await openMenu(page)
    await page.getByTestId('menu-search').fill('double validation')
  }
  await open(EMPLOYEE)
  await expect(page.getByTestId('menu-search-results')).toContainText('Rien à ce nom')
  await page.getByTestId('menu-search').fill('NOTE de frais')
  await expect(page.getByTestId('menu-search-results').getByRole('link')).toHaveAttribute(
    'href',
    '/expenses',
  )
  await open([...EMPLOYEE, 'settings.read'])
  await expect(page.getByTestId('menu-search-results').getByRole('link')).toHaveAttribute(
    'href',
    '/reglages#depenses/expense_double_validation_xaf',
  )
})

test('one’s photo or name opens the personal menu', async ({ page }) => {
  await signIn(page, [...EMPLOYEE, 'payslips.read_own'], 'Awa', true)
  await page.goto('/')
  await expect(page.getByTestId('me-sign-out')).toBeHidden()
  await page.getByTestId('me').click()
  const menu = page.locator('.menu-list').filter({ visible: true })
  await expect(menu.getByRole('link')).toHaveText([
    'Mon compte',
    'Mes fiches de paie',
    "Mode d'emploi",
  ])
  await expect(page.getByTestId('me-sign-out')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByTestId('me-sign-out')).toBeHidden()
})

test('a small panel always opens inside the screen', async ({ page }) => {
  await signIn(page, [...EMPLOYEE, 'payslips.read_own'], 'Awa', true)
  await page.route('**/api/expenses', (route) =>
    json(route, 200, {
      expenses: [],
      categories: [{ id: 'c-1', name: 'Transport', archived: false }],
      departments: [{ id: 'd-1', name: 'Opérations' }],
      can_manage_categories: false,
    }),
  )
  await page.goto('/expenses')
  await expect(page.getByTestId('expense-new')).toBeVisible()
  const buttons = page.locator('button[popovertarget]').filter({ visible: true })
  for (const button of await buttons.all()) {
    await button.click()
    const panel = page.locator('.popover:popover-open')
    await expect(panel).toBeVisible()
    // Sans attendre : le panneau est déjà à sa place quand son contenu apparaît.
    const out = await panel.evaluate((e) => {
      const { left, right, top, bottom } = e.getBoundingClientRect()
      const { clientWidth } = document.documentElement
      return left < 0 || right > clientWidth || top < 0 || bottom > innerHeight
    })
    expect(out, (await button.getAttribute('data-testid')) ?? '').toBe(false)
    await page.keyboard.press('Escape')
    await expect(panel).toHaveCount(0)
  }
  await page.getByTestId('me').click()
  await expect(page.getByTestId('me-sign-out')).toBeInViewport({ ratio: 1 })
})

test('without motion when the person asks for none', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await signIn(page, EMPLOYEE)
  await page.route('**/api/expenses', (route) =>
    json(route, 200, {
      expenses: [],
      categories: [{ id: 'c-1', name: 'Transport', archived: false }],
      departments: [{ id: 'd-1', name: 'Opérations' }],
      can_manage_categories: false,
    }),
  )
  await page.goto('/expenses')
  await page.getByTestId('expense-new').click()
  await expect(page.getByRole('dialog')).toBeVisible()
  const moving = await page.evaluate(() =>
    document
      .getAnimations()
      .filter((a) => Number(a.effect?.getTiming().duration) > 20)
      .map((a) => (a instanceof CSSAnimation ? a.animationName : 'transition')),
  )
  expect(moving).toEqual([])
})

test('on a small screen the menu shows the open page', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 560 })
  await signIn(page, [...FOUNDER, 'assets.use', 'partners.use', 'settings.read'], 'Awa', true)
  await page.goto('/patrimoine')
  await expect(page.locator('.nav-scroll [aria-current=page]')).toBeInViewport({ ratio: 1 })
})

test('a slow home page says that it is loading', async ({ page }) => {
  await signIn(page, EMPLOYEE, 'Awa')
  await page.route('**/api/todo', async (route) => {
    await new Promise((done) => setTimeout(done, 1500))
    await route.fallback()
  })
  await page.goto('/')
  const wait = page.getByTestId('home').getByRole('status', { name: 'Chargement' })
  await expect(wait).toBeVisible()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Bonjour, Awa')
  await expect(wait).toHaveCount(0)
})
