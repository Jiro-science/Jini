// Affichage, API simulée : un volet lisible sur un écran bas, et des noms jamais coupés dans
// l'organigramme (défauts trouvés en simulant une journée sur la démo).
import { expect, test, type Page, type Route } from '@playwright/test'

const json = (route: Route, body: unknown) =>
  route.fulfill({ contentType: 'application/json', body: JSON.stringify(body) })

async function signIn(page: Page, permissions: string[]) {
  await page.route('**/api/me', (route) =>
    json(route, {
      given_name: 'Fia',
      connected_at: '2026-12-18T08:00:00Z',
      session_expires_at: '2099-01-01T00:00:00Z',
      previous_login_at: null,
      functions: ['finance'],
      capacities: [],
      permissions,
      passkey_required: false,
      passkey_count: 1,
      second_passkey_required: false,
      bootstrap_review_pending: false,
    }),
  )
  await page.route('**/api/auth/session', (route) => json(route, { csrf_token: 'jeton' }))
  await page.route('**/api/todo', (route) =>
    json(route, { tasks: [], dashboard: { my_shares: null, total_shares: null } }),
  )
}

async function photo(page: Page, name: string) {
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/${name}-${test.info().project.name}.png`,
    })
}

test('a long form keeps the name and the close button in sight on a short screen', async ({
  page,
}) => {
  await page.setViewportSize({ width: page.viewportSize()?.width ?? 1280, height: 560 })
  await signIn(page, ['payroll.manage'])
  await page.route('**/api/payroll?*', (route) =>
    json(route, {
      period: '2026-12',
      departments: [],
      totals: { gross_xaf: '0', net_xaf: '0', payslips: 0 },
      employees: [
        {
          user_id: 'eli',
          name: 'Eli Fictif',
          department: null,
          contract: null,
          items: [],
          payslips: [],
        },
      ],
    }),
  )
  await page.goto('/paie')
  await page.getByTestId('payroll-person').getByRole('button').click()
  const sheet = page.getByTestId('payroll-sheet')
  if ((await page.getByTestId('payroll-contract-form').count()) === 0)
    await sheet.locator('.sheet-actions button').first().click()
  const form = page.getByTestId('payroll-contract-form')
  await expect(form).toBeVisible()
  const foot = await sheet.locator('.sheet-actions').boundingBox()
  for (const part of [sheet.getByRole('heading').first(), page.getByTestId('dialog-close')]) {
    const box = await part.boundingBox()
    expect((box?.y ?? 0) + (box?.height ?? 0)).toBeLessThanOrEqual((foot?.y ?? 0) + 1)
  }
  await photo(page, 'contrat-ecran-bas')
  // Le dernier bouton reste atteignable.
  await form.locator('button[type=submit]').scrollIntoViewIfNeeded()
  await expect(form.locator('button[type=submit]')).toBeInViewport()
})

test('names are never cut inside a word with six departments', async ({ page }) => {
  await signIn(page, ['directory.read'])
  const names = ['Mouele', 'Mbadinga', 'Moussavou', 'Abogo Nzé', 'Koumba', 'Boussougou']
  await page.route('**/api/departments', (route) =>
    json(route, {
      departments: names.map((_, n) => ({
        id: `d-${n}`,
        code: `d${n}`,
        name: `Pôle ${n + 1}`,
        active: true,
      })),
    }),
  )
  await page.route('**/api/directory', (route) =>
    json(route, {
      people: names.map((family_name, n) => ({
        user_id: `u-${n}`,
        given_name: 'Rachelle',
        family_name,
        functions: [
          { function: n === 5 ? 'technical_admin' : 'employee', department_id: `d-${n}` },
        ],
      })),
    }),
  )
  await page.goto('/directory')
  const people = page.locator('.org-branches .org-person')
  await expect(people).toHaveCount(6)
  // Un mot coupé occupe deux lignes : chaque mot doit tenir dans un seul rectangle.
  const cut = await people.evaluateAll((cards) =>
    cards.flatMap((card) => {
      const words: string[] = []
      const walker = document.createTreeWalker(card, NodeFilter.SHOW_TEXT)
      for (let node = walker.nextNode(); node; node = walker.nextNode())
        for (const match of (node.textContent ?? '').matchAll(/\S+/g)) {
          const range = document.createRange()
          range.setStart(node, match.index)
          range.setEnd(node, match.index + match[0].length)
          const tops = [...range.getClientRects()].map((rect) => Math.round(rect.top))
          if (new Set(tops).size > 1) words.push(match[0])
        }
      return words
    }),
  )
  expect(cut).toEqual([])
  // Aucun pôle hors du cadre.
  expect(
    await page.getByTestId('org-chart').evaluate((e) => e.scrollWidth - e.clientWidth),
  ).toBeLessThanOrEqual(0)
  // Une pyramide : tous les pôles sur la même ligne, autant à gauche qu'à droite du sommet.
  const poles = await page.getByTestId('org-chart').evaluate((chart) => {
    const box = chart.getBoundingClientRect()
    const middle = box.left + box.width / 2
    const all = [...chart.querySelectorAll('[data-testid=org-department]')].map((pole) =>
      pole.getBoundingClientRect(),
    )
    const centers = all.map(({ left, width }) => left + width / 2 - middle)
    return {
      lines: new Set(all.map(({ top }) => Math.round(top))).size,
      left: centers.filter((x) => x < -5).length,
      right: centers.filter((x) => x > 5).length,
    }
  })
  expect(poles).toEqual({ lines: 1, left: 3, right: 3 })
  // Rien de coupé en bas : la dernière carte tient dans le cadre.
  const below = await page.getByTestId('org-chart').evaluate((chart) => {
    const bottom = (e: Element) => e.getBoundingClientRect().bottom
    return Math.max(...[...chart.querySelectorAll('.org-person')].map(bottom)) - bottom(chart)
  })
  expect(below).toBeLessThanOrEqual(0)
  await photo(page, 'organigramme')
})

test('the chart is a pyramid: direction, then every department, then its team', async ({
  page,
}) => {
  await signIn(page, ['directory.read'])
  const poles = ['Commercial', 'Direction', 'Finance', 'Opérations', 'Pôle vide', 'Technique']
  const person = (family_name: string, fn: string, pole: number | null) => ({
    user_id: `${family_name}-${fn}`,
    given_name: 'Rachelle',
    family_name,
    functions: [{ function: fn, department_id: pole === null ? null : `d-${pole}` }],
  })
  await page.route('**/api/departments', (route) =>
    json(route, {
      departments: poles.map((name, n) => ({ id: `d-${n}`, code: `d${n}`, name, active: true })),
    }),
  )
  await page.route('**/api/directory', (route) =>
    json(route, {
      people: [
        person('Mintsa Ella', 'president', null),
        person('Ondo Mezui', 'general_manager', null),
        person('Mouele', 'employee', 0),
        person('Mbadinga', 'hr', 1),
        person('Moussavou', 'finance', 2),
        person('Abogo Nzé', 'department_head', 3),
        person('Koumba', 'employee', 3),
        person('Ndong', 'employee', 3),
        person('Boussougou', 'tech_admin', 5),
        ...['Un', 'Deux', 'Trois', 'Quatre'].map((name) => person(name, 'employee', 5)),
      ],
    }),
  )
  await page.goto('/directory')
  const chart = page.getByTestId('org-chart')
  const card = async (name: string) => {
    const box = await chart.locator('.org-person', { hasText: name }).boundingBox()
    if (!box) throw new Error(name)
    return { x: box.x + box.width / 2, top: box.y, bottom: box.y + box.height }
  }
  const [top, second, head, one, two] = [
    await card('Mintsa Ella'),
    await card('Ondo Mezui'),
    await card('Abogo Nzé'),
    await card('Koumba'),
    await card('Ndong'),
  ]
  // Chaque niveau sous le précédent, l'équipe ouverte à gauche et à droite de son responsable.
  expect(second.top).toBeGreaterThanOrEqual(top.bottom)
  expect(head.top).toBeGreaterThan(second.bottom)
  expect(one.top).toBeGreaterThan(head.bottom)
  expect(two.top).toBeCloseTo(one.top, 0)
  expect(one.x).toBeLessThan(head.x)
  expect(two.x).toBeGreaterThan(head.x)
  const overflow = () => chart.evaluate((e) => e.scrollWidth - e.clientWidth)
  expect(await overflow()).toBeLessThanOrEqual(0)
  await photo(page, 'organigramme-pyramide')
  // Sur téléphone : entière d'abord, puis à taille normale, en glissant dans son cadre.
  const zoom = page.getByTestId('org-zoom')
  if ((page.viewportSize()?.width ?? 0) < 600) {
    await zoom.click()
    await expect(zoom).toHaveAttribute('aria-pressed', 'true')
    expect(await overflow()).toBeGreaterThan(0)
    expect(await chart.evaluate((e) => e.scrollLeft)).toBeGreaterThan(0)
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth),
    ).toBeLessThanOrEqual(0)
    await photo(page, 'organigramme-agrandi')
    await zoom.click()
    expect(await overflow()).toBeLessThanOrEqual(0)
  }
})

test('the menu keeps its place while the rights are loading', async ({ page }) => {
  await signIn(page, ['directory.read'])
  let answer: () => void = () => undefined
  const wait = new Promise<void>((resolve) => (answer = resolve))
  await page.route('**/api/me', async (route) => {
    await wait
    await route.fallback()
  })
  await page.goto('/')
  await expect(page.locator('.nav-wait')).toHaveCount(1)
  answer()
  await expect(page.locator('.nav-wait')).toHaveCount(0)
})

test('a very long name wraps instead of widening the page', async ({ page }) => {
  await signIn(page, ['directory.read'])
  const long = 'Anticonstitutionnellement'.repeat(6)
  await page.route('**/api/departments', (route) =>
    json(route, { departments: [{ id: 'd', code: 'd', name: long, active: true }] }),
  )
  await page.route('**/api/directory', (route) =>
    json(route, {
      people: ['president', 'employee'].map((name) => ({
        user_id: name,
        given_name: long,
        family_name: long,
        functions: [{ function: name, department_id: 'd' }],
      })),
    }),
  )
  await page.goto('/directory')
  await expect(page.locator('.org-person').first()).toBeVisible()
  const { page: width, screen } = await page.evaluate(() => ({
    page: document.documentElement.scrollWidth,
    screen: Math.min(window.innerWidth, window.screen.width),
  }))
  expect(width).toBeLessThanOrEqual(screen)
})

test('a huge amount never widens the home page', async ({ page }) => {
  await signIn(page, ['expenses.read'])
  await page.route('**/api/todo', (route) =>
    json(route, { tasks: [], dashboard: { my_shares: 0, total_shares: 0 } }),
  )
  const expense = {
    id: 'e-1',
    description: 'Course client',
    author: 'Eli Fictif',
    mine: true,
    spent_on: '2026-12-24',
    submitted_at: '2026-12-24T09:00:00Z',
    status: 'rejected',
    payment_status: null,
    files: 1,
    corrections: [],
    amount_xaf: '9999999999999999',
  }
  await page.route('**/api/expenses', (route) =>
    json(route, { expenses: [expense], categories: [], departments: [] }),
  )
  await page.goto('/')
  await expect(page.getByTestId('home-expenses').locator('.amount')).toBeVisible()
  const extra = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(extra).toBeLessThanOrEqual(0)
})
