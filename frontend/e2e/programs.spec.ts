// Programmes et levées (§6.B), API simulée : la finance crée un programme à phases et une levée
// liée à une décision effective. Les règles (décision effective, prix RG-08, argent levé) :
// test_programs.py et test_policies_rounds.py.
import { expect, test, type Route } from '@playwright/test'

import { choose } from './forms.ts'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const VIEW = {
  programs: [
    {
      id: 'p-1',
      name: 'Application TaxiPay',
      rationale: "Développer l'application",
      phases: [{ id: 'f-1', position: 1, name: 'Phase 1', rationale: 'Première version' }],
      raised_xaf: '40000',
    },
  ],
  rounds: [],
  can_manage: true,
}

test('finance creates a program with phases and a round tied to a decision', async ({ page }) => {
  const posted: { url: string; body: unknown }[] = []
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-17T17:00:00Z' }),
  )
  await page.route('**/api/decisions', (route) =>
    json(route, 200, {
      decisions: [
        { id: 'd-1', title: 'Prix de la phase 1', effective: true },
        { id: 'd-2', title: 'En attente', effective: false },
      ],
    }),
  )
  await page.route('**/api/capital/programs', (route) => {
    if (route.request().method() === 'POST') {
      posted.push({ url: route.request().url(), body: route.request().postDataJSON() })
      return json(route, 201, VIEW)
    }
    return json(route, 200, VIEW)
  })
  await page.route('**/api/capital/rounds', (route) => {
    posted.push({ url: route.request().url(), body: route.request().postDataJSON() })
    return json(route, 201, VIEW)
  })
  await page.goto('/programmes')
  await expect(page.getByTestId('program')).toContainText('40')
  await page.getByTestId('program-new').click()
  await page.locator('input[name=program_name]').fill('Flotte de véhicules')
  await page.locator('input[name=program_rationale]').fill('Acheter des taxis')
  await page.getByTestId('program-phases').click()
  await page.locator('textarea[name=phases]').fill('Phase 1 : deux véhicules\nPhase 2')
  await page.getByTestId('program-submit').click()
  await expect.poll(() => posted.length).toBe(1)
  expect(posted[0]?.body).toEqual({
    name: 'Flotte de véhicules',
    rationale: 'Acheter des taxis',
    phases: [
      { name: 'Phase 1', rationale: 'deux véhicules' },
      { name: 'Phase 2', rationale: 'Acheter des taxis' },
    ],
  })
  await page.getByTestId('round-new').click()
  // Seules les décisions effectives sont proposées.
  await expect(page.locator('select[name=decision_id] option')).toHaveCount(2)
  await page.locator('input[name=round_name]').fill('Levée phase 1')
  await page.locator('select[name=decision_id]').selectOption('d-1')
  await page.getByTestId('round-program').click()
  await choose(page, 'program_id', 'p-1')
  await choose(page, 'phase_id', 'f-1')
  await page.locator('input[name=reference_price]').fill('10 000')
  await page.locator('input[name=opened_on]').fill('2026-11-02')
  await page.locator('input[name=round_rationale]').fill('Financer la phase 1')
  await page.getByTestId('round-submit').click()
  await expect.poll(() => posted.length).toBe(2)
  expect(posted[1]?.body).toMatchObject({
    decision_id: 'd-1',
    program_id: 'p-1',
    phase_id: 'f-1',
    reference_price: '10000',
    founder_price: null,
  })
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow).toBeLessThanOrEqual(0)
})
