// Cession d'actions de bout en bout (§6.H, lot 6), API simulée : le total et la part du capital
// sont calculés ; la cession est proposée au registre, l'acte rempli par Jini, puis envoyé à la
// signature du cédant et du cessionnaire.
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
      permissions: ['capital.read_own', 'capital.read', 'capital.propose', 'signatures.send'],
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
        { user_id: 'u-1', name: 'Ana Fictive', shareholder_id: 's-1' },
        { user_id: 'u-2', name: 'Eli Fictif', shareholder_id: 's-2' },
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
  await page.route('**/api/documents/generate', (route) => {
    calls.push({ url: route.request().url(), body: route.request().postDataJSON() })
    return json(route, 201, { file_id: 'act-1', name: 'Acte.pdf', provisional: true })
  })
  await page.route('**/api/signatures', (route) => {
    calls.push({ url: route.request().url(), body: route.request().postDataJSON() })
    return json(route, 201, {})
  })
  await page.goto('/capital')
  const wizard = page.getByTestId('transfer-wizard')
  await wizard.getByRole('combobox').first().selectOption('s-1')
  await wizard.getByRole('combobox').nth(1).selectOption('s-2')
  await page.getByTestId('transfer-shares').fill('20')
  await page.getByTestId('transfer-price').fill('5000')
  await expect(page.getByTestId('transfer-total')).toContainText('100')
  await expect(page.getByTestId('transfer-total')).toContainText('10.00 % du capital')
  await wizard.getByRole('button', { name: 'Proposer la cession et faire signer l’acte' }).click()
  await expect.poll(() => calls.length).toBe(3)
  expect(calls[0]?.body).toMatchObject({
    type: 'share_transfer',
    shareholder_id: 's-2',
    from_shareholder_id: 's-1',
    shares: 20,
    amount_original: '100000',
  })
  expect(calls[1]?.body).toEqual({ key: 'share_transfer_act', source_id: 'm-9' })
  expect(calls[2]?.body).toMatchObject({
    file_id: 'act-1',
    signers: [{ user_id: 'u-1' }, { user_id: 'u-2' }],
  })
})
