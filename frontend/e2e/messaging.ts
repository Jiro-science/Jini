import type { Locator, Page } from '@playwright/test'

// Messagerie simulée, commune aux parcours de cette page : deux personnes et le minimum d'API.

export const ME = '00000000-0000-4000-8000-000000000001'
export const OTHER = '00000000-0000-4000-8000-000000000002'
export const TEAM = '00000000-0000-4000-8000-000000000003'

const person = (id: string, given_name: string, family_name = 'Essai') => ({
  id,
  given_name,
  family_name,
  photo: null,
  contact: true,
  member: true,
  status: null,
  functions: [],
})

export const OVERVIEW = {
  me: ME,
  can_create_group: true,
  can_create_team: true,
  team_rules: [],
  rule_covers: {},
  rule_departments: [],
  read_receipts: true,
  preferences: {
    show_typing: true,
    enter_sends: true,
    density: 'airy',
    opening: 'last_read',
    show_excerpt: true,
    show_time: true,
    folded: [],
  },
  push_key: null,
  people: [person(ME, 'Awa'), person(OTHER, 'Marc', 'Ndong')],
  teams: [],
  conversations: [] as unknown[],
  former: [],
  reports_to_handle: 0,
  later: 0,
  activity: 0,
}

export const message = (id: string, seq: number, body: string, more: object = {}) => ({
  id,
  seq,
  author_id: ME,
  title: null as string | null,
  body,
  deleted: false,
  edited: false,
  pinned: false,
  at: '2026-12-23T08:00:00Z',
  reply_to: null,
  attachments: [],
  reactions: [],
  priority: 'normal',
  card: null,
  forwarded_author: null,
  saved: false,
  poll: null,
  banner: false,
  ...more,
})

export const ACCOUNT = {
  user_id: ME,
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
}

export async function signIn(page: Page, overview: object) {
  await page.route('**/api/**', (route) => route.fulfill({ status: 404, json: {} }))
  await page.route('**/api/auth/session', (route) =>
    route.fulfill({ json: { csrf_token: 'csrf', expires_at: '2099-01-01T00:00:00Z' } }),
  )
  await page.route('**/api/me', (route) =>
    route.fulfill({
      json: ACCOUNT,
    }),
  )
  await page.route('**/api/messaging', (route) => route.fulfill({ json: overview }))
}

/** Détail d'une conversation où tout le monde écrit. */
export const DETAIL = {
  participants: [ME, OTHER],
  can_write: true,
  can_delete: true,
  why_not: null as string | null,
  can_change: true,
  can_pin: true,
  can_close: false,
  owners: [] as string[],
  calls: ['all'] as string[],
  pinned: [] as unknown[],
  banner: null as unknown,
  can_banner: false,
  can_remove_banner: false,
  department_id: null,
  tabs: [] as string[],
  shared: null,
}

/** Ouvre les actions d'un message : appui long au doigt, « … » au survol. */
export async function openActions(target: Locator) {
  const touch = await target.page().evaluate(() => matchMedia('(pointer: coarse)').matches)
  if (!touch) {
    await target.hover()
    await target.getByTestId('message-more').click()
    return
  }
  const at = { pointerType: 'touch', isPrimary: true, bubbles: true, clientX: 100, clientY: 100 }
  await target.dispatchEvent('pointerdown', at)
  await target.page().getByTestId('message-actions').waitFor()
}
