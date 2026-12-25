// Données fictives, en quantité réaliste : une entreprise de vingt personnes après un an d'usage.
const id = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`
const ME = id(1)
const many = <T>(count: number, make: (n: number) => T) =>
  Array.from({ length: count }, (_, n) => make(n))
const at = (hoursAgo: number) =>
  new Date(Date.UTC(2026, 11, 24, 12) - hoursAgo * 3_600_000).toISOString()

const ACCOUNT = {
  user_id: ME,
  given_name: 'Awa',
  family_name: 'Exemple',
  email: null,
  photo: null,
  connected_at: at(1),
  session_expires_at: '2099-01-01T00:00:00Z',
  previous_login_at: null,
  functions: ['president'],
  capacities: ['founder'],
  employed: true,
  permissions: [
    'own_account.read',
    'messaging.use',
    'capital.read',
    'capital.read_own',
    'expenses.read',
    'expenses.submit',
    'directory.read',
    'vault.use',
    'signatures.use',
    'budgets.read',
  ],
  passkey_required: false,
  passkey_count: 1,
  second_passkey_required: false,
  bootstrap_review_pending: false,
}

const PEOPLE = many(20, (n) => ({
  id: id(n + 1),
  given_name: n === 0 ? 'Awa' : `Prénom${n}`,
  family_name: `Exemple${n}`,
  photo: null,
  contact: true,
  member: true,
  status: null,
  functions: [],
}))

const EXPENSES = many(300, (n) => ({
  id: `e-${n}`,
  department: ['Opérations', 'Commercial', 'Technique'][n % 3],
  category: ['Transport', 'Carburant', 'Fournitures'][n % 3],
  amount_original: `${(n + 1) * 1500}.00`,
  currency: 'XAF',
  amount_xaf: String((n + 1) * 1500),
  initial_xaf: null,
  spent_on: at(n * 24).slice(0, 10),
  due_on: null,
  description: `Dépense fictive numéro ${n + 1}`,
  rationale: 'Rendez-vous chez un partenaire',
  paid_by: 'employee',
  author: `Prénom${n % 20} Exemple`,
  mine: false,
  submitted_at: at(n * 24),
  status: n < 3 ? 'submitted' : 'approved',
  files: 1,
  rejection_reason: null,
  can_decide: n < 3,
  payment_status: n < 3 ? null : 'paid',
  paid_on: n < 3 ? null : at(n * 24).slice(0, 10),
  cancel_reason: null,
  can_withdraw: false,
  can_settle: false,
  corrections: [],
  can_correct: false,
}))

const POSITIONS = many(8, (n) => ({
  shareholder_id: `s-${n}`,
  name: `Associé Exemple ${n + 1}`,
  rank: n,
  shares: 125,
  percent: '12.50',
  subscribed_xaf: '1250000',
  paid_xaf: '1000000',
  remaining_xaf: '250000',
  next_due: '2027-03-31',
}))
const CAPITAL = {
  total_shares: 1000,
  positions: POSITIONS,
  movements: many(60, (n) => ({
    id: `m-${n}`,
    type: 'subscription',
    status: 'effective',
    shareholder_id: `s-${n % 8}`,
    from_shareholder_id: null,
    shares: 10,
    currency: 'XAF',
    amount_original: '100000.00',
    amount_xaf: '100000',
    unit_price: '10000.00',
    due_date: '2027-03-31',
    occurred_on: at(n * 100).slice(0, 10),
    rationale: 'Souscription fictive',
    proposed_at: at(n * 100),
    file_ids: [],
    can_validate: false,
    can_oppose: false,
    blocked: false,
    mine: false,
    verified_by_me: false,
    contested: false,
  })),
  detail: true,
  my_shareholder_id: 's-0',
  objection_days: 7,
  history: many(12, (n) => ({ at: at((12 - n) * 700), total_shares: (n + 1) * 80 })),
}

const line = (n: number) => ({
  id: id(1000 + n),
  kind: n % 3 === 0 ? 'direct' : 'group',
  name: `Conversation ${n + 1}`,
  named: true,
  team_id: null,
  general: false,
  person_id: n % 3 === 0 ? id(2 + (n % 19)) : null,
  last: {
    excerpt: 'Bien reçu, merci',
    author_id: id(2),
    at: at(n),
    has_files: false,
    has_card: false,
  },
  unread: n < 4 ? 2 : 0,
  mentions: 0,
  marked_unread: false,
  pinned: n < 2,
  private: false,
  closed: false,
  hidden: false,
  notify: 'all',
})
const OVERVIEW = {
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
  people: PEOPLE,
  teams: [],
  conversations: many(120, line),
  former: [],
  reports_to_handle: 0,
  later: 0,
  activity: 3,
}

const TODO = {
  tasks: many(3, (n) => ({
    kind: 'expense_validate',
    path: '/expenses',
    resource_id: `e-${n}`,
    due_at: null,
  })),
  dashboard: { my_shares: 125, total_shares: 1000 },
}

const ANSWERS: Record<string, unknown> = {
  '/api/me': ACCOUNT,
  '/api/health': { status: 'ok' },
  '/api/auth/session': {
    csrf_token: 'csrf',
    closes_at: '2099-01-01T00:00:00Z',
    expires_at: '2099-01-01T00:00:00Z',
  },
  '/api/guide': { sections: [] },
  '/api/todo': TODO,
  '/api/expenses': {
    expenses: EXPENSES,
    categories: [{ id: 'c-1', name: 'Transport' }],
    departments: [{ id: 'd-1', name: 'Opérations' }],
    can_manage_categories: false,
  },
  '/api/capital': CAPITAL,
  '/api/capital/contributions': { everyone: true, stages: [] },
  '/api/capital/reports': { reports: [] },
  '/api/messaging': OVERVIEW,
  '/api/messaging/unread': { conversations: 4 },
  '/api/messaging/presence': { online: [id(2)] },
}

export const answers = (path: string): unknown => ANSWERS[path]
