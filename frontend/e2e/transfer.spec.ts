// Cession d'actions de bout en bout (§6.H, lot 6), API simulée : le total et la part du capital
// sont calculés ; la cession part au registre, Jini remplit l'acte, et l'envoi à signer connaît
// déjà les deux parties.
import { expect, test, type Route } from '@playwright/test'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

test('finance proposes a transfer, Jini fills the deed and sends it for signature', async ({
  page,
}) => {
  const calls: { url: string; body: unknown }[] = []
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-18T17:00:00Z' }),
  )
  await page.route('**/api/me', (route) =>
    json(route, 200, {
      connected_at: '2026-11-18T08:00:00Z',
      session_expires_at: '2026-11-18T20:00:00Z',
      previous_login_at: null,
      functions: ['finance'],
      capacities: [],
      permissions: [
        'capital.read_own',
        'capital.read',
        'capital.propose',
        'signatures.send',
        'templates.use',
      ],
      passkey_count: 2,
      passkey_required: false,
      second_passkey_required: false,
      bootstrap_review_pending: false,
    }),
  )
  await page.route('**/api/capital/reports', (route) => json(route, 200, { reports: [] }))
  await page.route('**/api/capital/people', (route) =>
    json(route, 200, {
      people: [
        {
          user_id: '00000000-0000-4000-8000-000000000001',
          name: 'Ana Fictive',
          shareholder_id: 's-1',
        },
        {
          user_id: '00000000-0000-4000-8000-000000000002',
          name: 'Eli Fictif',
          shareholder_id: 's-2',
        },
      ],
    }),
  )
  await page.route('**/api/capital', (route) =>
    json(route, 200, {
      total_shares: 200,
      positions: [
        {
          shareholder_id: 's-1',
          name: 'Ana Fictive',
          shares: 60,
          percent: '30.00',
          subscribed_xaf: null,
          paid_xaf: null,
          remaining_xaf: null,
          next_due: null,
        },
        {
          shareholder_id: 's-2',
          name: 'Eli Fictif',
          shares: 140,
          percent: '70.00',
          subscribed_xaf: null,
          paid_xaf: null,
          remaining_xaf: null,
          next_due: null,
        },
      ],
      movements: [],
      detail: true,
      my_shareholder_id: null,
      objection_days: 7,
      history: [],
    }),
  )
  await page.route('**/api/capital/movements', (route) => {
    calls.push({ url: route.request().url(), body: route.request().postDataJSON() })
    return json(route, 201, { id: 'm-9', blocked: false })
  })
  await page.route('**/api/decisions', (route) => json(route, 200, { decisions: [] }))
  await page.route('**/api/templates/acte_cession/from-register', (route) => {
    calls.push({ url: route.request().url(), body: route.request().postDataJSON() })
    return json(route, 201, {
      id: '00000000-0000-4000-8000-00000000000a',
      name: 'Acte de cession.pdf',
      kind: 'pdf',
      size_bytes: 10,
      uploaded_at: '2026-11-18T10:00:00Z',
    })
  })
  await page.goto('/capital/registre')
  await page.getByTestId('transfer-new').click()
  const form = page.getByTestId('transfer-form')
  await form.locator('select[name=seller]').selectOption('s-1')
  await form.locator('select[name=buyer]').selectOption('s-2')
  await form.locator('input[name=shares]').fill('20')
  await form.locator('input[name=price]').fill('5000')
  await expect(page.getByTestId('transfer-total')).toContainText('10 % du capital')
  await page.getByTestId('transfer-submit').click()
  await expect(page.getByTestId('deed-ready')).toBeVisible()
  expect(calls).toHaveLength(2)
  expect(calls[0]?.body).toMatchObject({
    type: 'share_transfer',
    shareholder_id: 's-2',
    from_shareholder_id: 's-1',
    shares: 20,
    amount_original: '100000',
  })
  expect(calls[1]?.body).toEqual({ source_id: 'm-9' })
  const link = page.getByRole('link', { name: 'Faire signer' })
  expect(decodeURIComponent((await link.getAttribute('href')) ?? '')).toContain(
    'signers=00000000-0000-4000-8000-000000000001,00000000-0000-4000-8000-000000000002',
  )
})
