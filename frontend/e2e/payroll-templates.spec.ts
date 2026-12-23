// Modèles et paie (SPEC §6.H, §6.J, ADR-0048), API simulée : créer un document et le faire
// signer, lire le fichier du comptable avant de créer les fiches, ouvrir sa propre fiche.
import { expect, test, type Page, type Route } from '@playwright/test'

import { chooseMonth } from './forms.ts'

const MADE = '11111111-2222-4333-8444-555555555555'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

async function signIn(page: Page, permissions: string[]) {
  await page.route('**/api/me', (route) =>
    json(route, 200, {
      given_name: 'Fia',
      connected_at: '2026-12-18T08:00:00Z',
      session_expires_at: '2026-12-18T20:00:00Z',
      previous_login_at: null,
      functions: ['finance'],
      capacities: [],
      permissions,
      passkey_required: false,
      passkey_count: 2,
      second_passkey_required: false,
      bootstrap_review_pending: false,
    }),
  )
  await page.route('**/api/auth/session', (route) => json(route, 200, { csrf_token: 'jeton' }))
  await page.route('**/api/todo', (route) =>
    json(route, 200, { tasks: [], dashboard: { my_shares: null, total_shares: null } }),
  )
  await page.route('**/api/directory', (route) => json(route, 200, { people: [] }))
}

const TEMPLATE = {
  code: 'recu_paiement',
  name: 'Reçu de paiement',
  help: "Quand l'entreprise reçoit de l'argent",
  version: 0,
  status: 'provisional',
  payslip: false,
  updated_at: null,
  fields: [
    { name: 'nom_payeur', label: 'Nom du payeur', kind: 'text' },
    { name: 'montant_recu', label: 'Montant reçu', kind: 'amount' },
    { name: 'date_paiement', label: 'Date du paiement', kind: 'date' },
    { name: 'representant', label: "Représentant de l'entreprise", kind: 'text' },
  ],
}

test('a template becomes a form, then a document ready to sign', async ({ page }) => {
  let sent: unknown
  await signIn(page, ['templates.use', 'signatures.use'])
  await page.route('**/api/templates', (route) =>
    json(route, 200, {
      templates: [TEMPLATE],
      can_validate: false,
      representative: 'Pia Fictif',
      people: [],
    }),
  )
  await page.route('**/api/templates/recu_paiement/documents', (route) => {
    sent = route.request().postDataJSON()
    return json(route, 201, { id: MADE, name: 'Reçu.pdf', kind: 'pdf', size_bytes: 10 })
  })
  await page.goto('/modeles')
  await page.getByTestId('template').getByRole('button').click()
  await expect(page.getByTestId('template-window')).toContainText('PROVISOIRE')
  await expect(page.getByTestId('template-validate')).toHaveCount(0)
  await page.getByLabel('Nom du payeur').fill('Société Fictive')
  await page.getByLabel('Montant reçu').fill('450000')
  await page.getByLabel('Date du paiement').fill('2026-12-18')
  await page.getByTestId('template-create').click()
  await expect(page.getByTestId('template-made')).toContainText('est prêt')
  expect(sent).toEqual({
    title: 'Reçu de paiement',
    values: {
      nom_payeur: 'Société Fictive',
      montant_recu: '450\u00a0000\u00a0XAF',
      date_paiement: '18/12/2026',
      representant: 'Pia Fictif',
    },
  })
  const link = page.getByRole('link', { name: 'Faire signer' })
  await expect(link).toHaveAttribute('href', new RegExp(`^/signatures#document=${MADE}`))
})

test('a refused template says what to fix in Word', async ({ page }) => {
  await signIn(page, ['templates.use'])
  await page.route('**/api/files', (route) =>
    json(route, 201, { id: MADE, name: 'm.docx', kind: 'docx', size_bytes: 3, uploaded_at: 'x' }),
  )
  await page.route('**/api/templates', (route) =>
    route.request().method() === 'GET'
      ? json(route, 200, {
          templates: [TEMPLATE],
          can_validate: false,
          representative: null,
          people: [],
        })
      : json(route, 422, {
          detail: { code: 'template_refused', message: "Un champ s'écrit {{ nom_du_champ }}." },
        }),
  )
  await page.goto('/modeles')
  await page.getByTestId('template').getByRole('button').click()
  await page.getByTestId('template-replace').click()
  await page.getByTestId('template-file').setInputFiles({
    name: 'm.docx',
    mimeType: 'application/octet-stream',
    buffer: Buffer.from('mod'),
  })
  await page.getByLabel('Pourquoi').fill('Essai')
  await page.getByRole('button', { name: 'Enregistrer le modèle' }).click()
  await expect(page.getByTestId('template-error')).toContainText('nom_du_champ')
})

const VIEW = {
  period: '2026-12',
  departments: [],
  totals: { gross_xaf: '0', net_xaf: '0', payslips: 0 },
  employees: [
    {
      user_id: 'p1',
      name: 'Eli Fictif',
      department: null,
      contract: {
        job_title: 'Développeur',
        department_id: null,
        contract_type: 'permanent',
        hired_on: '2026-03-01',
        ended_on: null,
        base_salary_xaf: '400000',
      },
      items: [],
      payslips: [],
    },
  ],
}

function row(net: string, problems: string[]) {
  return {
    line: 4,
    name: 'Eli Fictif',
    gross: '450000',
    deductions: '60000',
    net,
    lines: [{ label: 'CNSS', amount: '60000' }],
    rectifies: false,
    problems,
  }
}

test('the accountant file is checked before any payslip exists', async ({ page }) => {
  let wrong = true
  let committed: unknown
  await signIn(page, ['payroll.manage'])
  await page.route('**/api/payroll?*', (route) => json(route, 200, VIEW))
  await page.route('**/api/files', (route) =>
    json(route, 201, { id: MADE, name: 'p.xlsx', kind: 'xlsx', size_bytes: 3, uploaded_at: 'x' }),
  )
  await page.route('**/api/payroll/import/preview', (route) =>
    json(route, 200, {
      rows: [wrong ? row('1', ['Le net ne correspond pas']) : row('390000', [])],
      problem: null,
      absent: wrong ? [] : ['Paul Modèle'],
      ready: !wrong,
    }),
  )
  await page.route('**/api/payroll/import/commit', (route) => {
    committed = route.request().postDataJSON()
    return json(route, 200, { payslips: 1 })
  })
  const file = {
    name: 'p.xlsx',
    mimeType: 'application/octet-stream',
    buffer: Buffer.from('abc'),
  }
  await page.goto('/paie')
  await chooseMonth(page, 'payroll-month', '2026-12')
  await page.getByTestId('payroll-file').setInputFiles(file)
  await expect(page.getByTestId('payroll-row')).toContainText('Le net ne correspond pas')
  await expect(page.getByTestId('payroll-commit')).toHaveCount(0)
  await page.getByTestId('dialog-close').click()
  wrong = false
  await page.getByTestId('payroll-file').setInputFiles(file)
  await expect(page.getByTestId('payroll-preview')).toContainText('CNSS')
  await expect(page.getByTestId('payroll-preview')).toContainText('Paul Modèle')
  await page.getByTestId('payroll-commit').click()
  await expect(page.getByTestId('payroll-preview')).toHaveCount(0)
  expect(committed).toEqual({ period: '2026-12', file_id: MADE, rationale: null })
})

test('a monthly item goes out with its reason', async ({ page }) => {
  let sent: unknown
  await signIn(page, ['payroll.manage'])
  await page.route('**/api/payroll?*', (route) => json(route, 200, VIEW))
  await page.route('**/api/payroll/items', (route) => {
    sent = route.request().postDataJSON()
    return json(route, 201, {})
  })
  await page.goto('/paie')
  await chooseMonth(page, 'payroll-month', '2026-12')
  await page.getByTestId('payroll-person').getByRole('button').click()
  await page.getByTestId('payroll-add-item').click()
  await page.getByLabel('Montant (XAF)').fill('50 000')
  await page.getByLabel('Pourquoi').fill('Prime de lancement')
  await page.getByRole('button', { name: "Ajouter l'élément" }).click()
  await expect(page.getByTestId('payroll-item-form')).toHaveCount(0)
  expect(sent).toEqual({
    kind: 'bonus',
    quantity: '50000',
    rationale: 'Prime de lancement',
    user_id: 'p1',
    period: '2026-12',
  })
})

test('an employee sees only a page of their own payslips', async ({ page }) => {
  await signIn(page, ['payslips.read_own', 'own_account.read'])
  await page.route('**/api/payslips', (route) =>
    json(route, 200, {
      payslips: ['s2', 's1'].map((id) => ({
        id,
        period: '2026-12',
        source: 'generated',
        rectification: id === 's2',
        rationale: id === 's2' ? 'Erreur de taux' : null,
        created_at: '2026-12-18T10:00:00Z',
      })),
    }),
  )
  await page.goto('/fiches-de-paie')
  const rows = page.getByTestId('my-payslip')
  await expect(rows).toHaveCount(2)
  await expect(rows.first()).toContainText('Erreur de taux')
  await expect(rows.last()).toContainText('Remplacée')
  await expect(page.getByTestId('nav-menu-payroll')).toHaveCount(0)
})
