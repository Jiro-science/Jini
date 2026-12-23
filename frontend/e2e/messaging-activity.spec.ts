import { expect, test } from '@playwright/test'

// Fil d'activité (SPEC §6.L), API simulée : seule la liste défile, jamais la page.

const ME = '00000000-0000-4000-8000-000000000001'
const OTHER = '00000000-0000-4000-8000-000000000002'
const TEAM = '00000000-0000-4000-8000-000000000003'

const person = (id: string, given_name: string) => ({
  id,
  given_name,
  family_name: 'Essai',
  photo: null,
  contact: true,
  member: true,
  status: null,
})

const OVERVIEW = {
  me: ME,
  can_create_group: true,
  can_create_team: true,
  read_receipts: true,
  push_key: null,
  people: [person(ME, 'Awa'), person(OTHER, 'Marc')],
  teams: [],
  conversations: [],
  former: [],
  reports_to_handle: 0,
  later: 0,
  activity: 30,
}

const ITEMS = Array.from({ length: 30 }, (_, index) => ({
  kind: 'added',
  at: new Date(Date.UTC(2026, 11, 1, 8, index)).toISOString(),
  by: OTHER,
  conversation_id: TEAM,
  message_id: null,
  thread_id: null,
  excerpt: null,
  reaction: null,
  team_id: TEAM,
  shared_history: false,
  unread: true,
}))

test('a long activity list scrolls by itself, not the page', async ({ page }) => {
  await page.route('**/api/**', (route) => route.fulfill({ status: 404, json: {} }))
  await page.route('**/api/auth/session', (route) =>
    route.fulfill({ json: { csrf_token: 'csrf', expires_at: '2099-01-01T00:00:00Z' } }),
  )
  await page.route('**/api/me', (route) =>
    route.fulfill({
      json: {
        given_name: 'Awa',
        connected_at: '2026-12-18T08:00:00Z',
        session_expires_at: '2099-01-01T00:00:00Z',
        previous_login_at: null,
        functions: ['employee'],
        capacities: [],
        permissions: ['own_account.read', 'messaging.use'],
        passkey_required: false,
        passkey_count: 1,
        second_passkey_required: false,
        bootstrap_review_pending: false,
      },
    }),
  )
  await page.route('**/api/messaging', (route) => route.fulfill({ json: OVERVIEW }))
  await page.route('**/api/messaging/activity**', (route) =>
    route.fulfill({ json: { items: ITEMS } }),
  )
  await page.goto('/messagerie')
  await page.getByTestId('section-activity').click()
  await expect(page.getByTestId('activity').first()).toBeVisible()
  const heights = await page.evaluate(() => {
    const list = document.querySelector('[data-testid=activity-list]')!
    const root = document.documentElement
    return {
      page: root.scrollHeight - root.clientHeight,
      list: list.scrollHeight - list.clientHeight,
    }
  })
  expect(heights.list).toBeGreaterThan(0)
  // Un pixel d'arrondi : la hauteur de l'écran simulé n'est pas entière.
  expect(heights.page).toBeLessThanOrEqual(1)
})
