// Registre des décisions (#17), API simulée : le Président lève un mouvement suspendu. L'effet
// réel (statut, délai, effet) est vérifié par test_decisions.py.
import { expect, test, type Route } from '@playwright/test'

import { choose } from './forms.ts'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

test('the President records a decision lifting a suspended movement', async ({ page }) => {
  let recorded: Record<string, unknown> | null = null
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-17T17:00:00Z' }),
  )
  await page.route('**/api/decisions', (route) => {
    if (route.request().method() === 'POST') {
      recorded = route.request().postDataJSON() as Record<string, unknown>
      return json(route, 201, {})
    }
    return json(route, 200, { decisions: [] })
  })
  await page.route('**/api/capital', (route) =>
    json(route, 200, {
      total_shares: 0,
      positions: [],
      detail: true,
      my_shareholder_id: null,
      objection_days: 7,
      movements: [
        {
          id: 'm-1',
          status: 'suspended',
          occurred_on: '2026-11-01',
          shares: 100,
          rationale: 'Souscription',
        },
      ],
    }),
  )
  await page.goto('/decisions')
  await page.getByTestId('decision-new').click()
  const form = page.getByTestId('decision-record')
  await form.locator('input[name=title]').fill('Assemblée du 16 novembre')
  await form
    .locator('textarea[name=summary]')
    .fill("L'opposition est examinée, le mouvement reprend")
  await form.getByRole('combobox').first().selectOption('m-1')
  await form.getByRole('button', { name: 'Inscrire' }).click()
  await expect.poll(() => recorded).not.toBeNull()
  expect(recorded).toMatchObject({ capital_movement_id: 'm-1', capital_outcome: 'lift' })
})

test('finance records the form, the participants and a link, then gets the minutes', async ({
  page,
}) => {
  let recorded: Record<string, unknown> | null = null
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-17T17:00:00Z' }),
  )
  await page.route('**/api/me', (route) =>
    json(route, 200, {
      connected_at: '2026-11-18T08:00:00Z',
      session_expires_at: '2026-11-18T20:00:00Z',
      previous_login_at: null,
      functions: ['finance'],
      capacities: [],
      permissions: ['decisions.read', 'decisions.record', 'templates.use'],
      passkey_count: 2,
      passkey_required: false,
      second_passkey_required: false,
      bootstrap_review_pending: false,
    }),
  )
  await page.route('**/api/directory', (route) =>
    json(route, 200, {
      people: [{ user_id: 'u-1', given_name: 'Ana', family_name: 'Fictive', functions: [] }],
    }),
  )
  await page.route('**/api/people/pending', (route) =>
    json(route, 200, {
      people: [
        { user_id: 'u-7', name: 'Noé Inventé', purpose: 'employee', signed_up_at: '2026-11-17' },
      ],
    }),
  )
  await page.route('**/api/objectives', (route) =>
    json(route, 200, {
      objectives: [{ id: 'o-1', title: 'Ouvrir à Port-Gentil' }],
      can_create: false,
      departments: [],
      people: [],
    }),
  )
  await page.route('**/api/decisions', (route) => {
    if (route.request().method() === 'POST') {
      recorded = route.request().postDataJSON() as Record<string, unknown>
      return json(route, 201, {})
    }
    return json(route, 200, {
      decisions: [
        {
          id: 'x-1',
          decided_on: '2026-11-16',
          title: 'Nouveau siège',
          summary: 'Le siège change.',
          capital_movement_id: null,
          capital_outcome: null,
          form: 'assembly',
          grounds: 'Les bureaux sont trop petits.',
          participants: ['Ana Fictive', 'Maître Exemple'],
          links: [{ target_type: 'objective', target_id: 'o-1', label: 'Ouvrir à Port-Gentil' }],
          recorded_by: 'Ana Fictive',
          effective: true,
          can_confirm: false,
        },
      ],
    })
  })
  let source: unknown = null
  await page.route('**/api/templates/proces_verbal/from-register', (route) => {
    source = route.request().postDataJSON()
    return json(route, 201, {
      id: '00000000-0000-4000-8000-00000000000a',
      name: 'Procès-verbal.pdf',
      kind: 'pdf',
      size_bytes: 10,
      uploaded_at: '2026-11-18T10:00:00Z',
    })
  })
  await page.goto('/decisions')
  await page.getByTestId('decision-new').click()
  const form = page.getByTestId('decision-record')
  await form.locator('input[name=title]').fill('Arrivée de Noé')
  await form.locator('textarea[name=summary]').fill('Noé rejoint la finance.')
  await form.getByText('Forme, motifs et participants').click()
  await choose(form, 'form', 'president')
  await form.getByLabel('Ana Fictive').check()
  await form.locator('input[name=others]').fill('Maître Exemple, ')
  await page.getByTestId('decision-link').selectOption('objective:o-1')
  await page.getByTestId('decision-add-appointment').click()
  // Une personne inscrite par un lien se choisit ici : c'est la décision qui lui donne un rôle.
  await form.locator('select[name=person]').selectOption('u-7')
  await form.locator('select[name=role]').selectOption('finance')
  await form.getByRole('button', { name: 'Inscrire' }).click()
  await expect.poll(() => recorded).not.toBeNull()
  expect(recorded).toMatchObject({
    form: 'president',
    participants: [{ user_id: 'u-1' }, { name: 'Maître Exemple' }],
    links: [{ target_type: 'objective', target_id: 'o-1' }],
    appointments: [{ kind: 'appoint', person_id: 'u-7', function: 'finance' }],
  })
  await page.getByTestId('decision').getByRole('button').click()
  const sheet = page.getByTestId('decision-sheet')
  await expect(sheet).toContainText('Assemblée')
  await expect(sheet).toContainText('Les bureaux sont trop petits.')
  await expect(sheet).toContainText('Objectif : Ouvrir à Port-Gentil')
  await page.getByTestId('deed-create').click()
  await expect(page.getByTestId('deed-ready')).toBeVisible()
  expect(source).toEqual({ source_id: 'x-1' })
})
