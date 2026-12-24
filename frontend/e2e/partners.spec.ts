// Partenaires (SPEC §6.I), API simulée : la direction crée une fiche ; le référent change le
// statut avec un pourquoi ; un membre du pôle commente sans pouvoir changer le statut ; « Envoyer
// à la signature » ouvre une demande liée. Les règles (visibilité par pôle, référent, « signé »
// par la signature seulement) sont vérifiées par test_partners.py.
import { expect, test, type Page, type Route } from '@playwright/test'

import { choose } from './forms.ts'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const DETAIL = {
  id: 'p-1',
  name: 'Station Akanda',
  contact: 'M. Fictif',
  reason: 'Recharge des taxis la nuit',
  status: 'in_discussion',
  departments: ['Opérations'],
  referent: 'Pia Fictive',
  history: [
    {
      status: 'in_discussion',
      reason: 'Fiche créée',
      by: 'Pia Fictive',
      at: '2026-12-01T10:00:00Z',
    },
  ],
  comments: [],
  next_statuses: ['to_sign', 'ended'],
  can_send_for_signature: true,
  signature_requests: 0,
}

async function mock(page: Page, referent: boolean) {
  const posted: { path: string; body: unknown }[] = []
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-12-01T17:00:00Z' }),
  )
  await page.route('**/api/partners**', (route) => {
    const url = new URL(route.request().url())
    if (route.request().method() === 'POST') {
      posted.push({ path: url.pathname, body: route.request().postDataJSON() })
      return json(route, 201, DETAIL)
    }
    if (url.pathname.endsWith('/p-1'))
      return json(
        route,
        200,
        referent ? DETAIL : { ...DETAIL, next_statuses: [], can_send_for_signature: false },
      )
    return json(route, 200, {
      partners: [
        {
          id: 'p-1',
          name: 'Station Akanda',
          status: 'in_discussion',
          departments: ['Opérations'],
          referent: 'Pia Fictive',
          updated_at: '2026-12-01T10:00:00Z',
        },
      ],
      can_create: referent,
      departments: referent ? [{ id: 'd-1', name: 'Opérations' }] : [],
      people: referent ? [{ id: 'u-1', name: 'Pia Fictive' }] : [],
    })
  })
  return posted
}

test('the direction creates a partner and the referent moves it', async ({ page }) => {
  const posted = await mock(page, true)
  await page.goto('/partenaires')
  await page.getByTestId('partner-new').click()
  const form = page.getByTestId('partner-create')
  await form.locator('input[name=name]').fill('Garage Owendo')
  await form.locator('textarea[name=reason]').fill('Entretien de la flotte')
  await page.getByTestId('partner-referent').selectOption('u-1')
  await form.getByLabel('Opérations').check()
  await page.getByTestId('partner-create-send').click()
  await expect(page.getByTestId('partner-create')).toHaveCount(0)

  await page.getByTestId('partner').getByRole('button').click()
  await expect(page.getByTestId('partner-sign')).toHaveAttribute(
    'href',
    '/signatures?partenaire=p-1',
  )
  await choose(page, 'next', 'to_sign')
  await page.getByTestId('partner-reason').fill('Devis accepté')
  await page.getByTestId('partner-move-send').click()
  await expect.poll(() => posted.length).toBe(2)
  expect(posted[0]).toEqual({
    path: '/api/partners',
    body: expect.objectContaining({
      name: 'Garage Owendo',
      referent_id: 'u-1',
      department_ids: ['d-1'],
      status: 'targeted',
    }),
  })
  expect(posted[1]).toEqual({
    path: '/api/partners/p-1/status',
    body: { status: 'to_sign', reason: 'Devis accepté' },
  })
})

test('a department member follows and comments but does not move the status', async ({ page }) => {
  const posted = await mock(page, false)
  await page.goto('/partenaires')
  await expect(page.getByTestId('partner-new')).toHaveCount(0)
  await page.getByTestId('partner').getByRole('button').click()
  await expect(page.getByTestId('partner-move')).toHaveCount(0)
  await expect(page.getByTestId('partner-sign')).toHaveCount(0)
  await page.getByTestId('partner-comment').fill('Ils ouvrent à 22 h')
  await page.getByTestId('partner-comment-send').click()
  await expect.poll(() => posted.length).toBe(1)
  expect(posted[0]).toEqual({
    path: '/api/partners/p-1/comments',
    body: { body: 'Ils ouvrent à 22 h' },
  })
})

test('a role without access reads a clear refusal, not an error', async ({ page }) => {
  await mock(page, false)
  await page.route('**/api/partners', (route) => json(route, 403, { detail: 'refused' }))
  await page.goto('/partenaires')
  await expect(page.getByRole('alert')).toContainText('ne vous sont pas ouverts')
})
