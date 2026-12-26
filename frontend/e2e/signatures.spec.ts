// Signature électronique (SPEC §6.H), API simulée : un salarié signe après consentement ; un
// signataire externe reçoit un code et signe depuis son lien ; un tiers vérifie un document par
// son code. Les règles (ordre, code, scellement, copies, périmètre) sont vérifiées par
// test_signatures.py.
import { expect, test, type Page, type Route } from '@playwright/test'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

// Un vrai PDF d'une page A4, pour que le document s'affiche.
function pdf(): Buffer {
  const text = 'BT /F1 18 Tf 60 760 Td (Contrat de prestation) Tj ET'
  const objects = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R ' +
      '/Resources << /Font << /F1 5 0 R >> >> >>',
    `<< /Length ${text.length} >>\nstream\n${text}\nendstream`,
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
  ]
  let body = '%PDF-1.4\n'
  const offsets = objects.map((object, i) => {
    const at = body.length
    body += `${i + 1} 0 obj\n${object}\nendobj\n`
    return at
  })
  const xref = body.length
  body += `xref\n0 6\n0000000000 65535 f \n`
  for (const at of offsets) body += `${String(at).padStart(10, '0')} 00000 n \n`
  body += `trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`
  return Buffer.from(body)
}

async function draw(page: Page) {
  const pad = page.getByTestId('signature-pad')
  await expect(page.getByTestId('signature-pad-done')).toBeDisabled()
  const box = await pad.boundingBox()
  if (!box) throw new Error('cadre de signature absent')
  await page.mouse.move(box.x + box.width * 0.2, box.y + box.height * 0.6)
  await page.mouse.down()
  for (const [x, y] of [
    [0.35, 0.2],
    [0.45, 0.7],
    [0.6, 0.3],
    [0.8, 0.5],
  ] as const)
    await page.mouse.move(box.x + box.width * x, box.y + box.height * y, { steps: 4 })
  await page.mouse.up()
  await page.getByTestId('signature-pad-done').click()
}

const DIGEST = 'a'.repeat(64)
const REQUEST = {
  id: 'r-1',
  title: 'Contrat de prestation',
  message: null,
  status: 'in_progress',
  sealed: false,
  sender: 'Fia Finance',
  created_at: '2026-11-18T10:00:00Z',
  expires_at: '2026-12-01T10:00:00Z',
  sequential: true,
  document_sha256: DIGEST,
  signers: [{ name: 'Eli Fictif', external: false, status: 'to_sign', signed_at: null }],
  my_status: 'to_sign',
  my_fields: [
    {
      id: 'f-1',
      label: 'Mention',
      kind: 'mention',
      required: true,
      expected: 'Lu et approuvé',
      place: { page: 1, x: 0.1, y: 0.5, width: 0.35, height: 0.03 },
    },
    {
      id: 'f-2',
      label: 'Signature',
      kind: 'signature',
      required: true,
      expected: null,
      place: { page: 1, x: 0.55, y: 0.75, width: 0.3, height: 0.085 },
    },
  ],
  can_sign: true,
  can_cancel: false,
  consent: `Je reconnais avoir lu le document identifié par l'empreinte ${DIGEST} et je le signe.`,
  verification_code: null,
}

async function session(page: Page) {
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-18T17:00:00Z' }),
  )
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow).toBeLessThanOrEqual(0)
}

test('an employee signs after an explicit consent', async ({ page }) => {
  await session(page)
  const calls: { url: string; body: unknown }[] = []
  await page.route('**/api/directory', (route) => json(route, 200, { people: [] }))
  await page.route('**/api/signatures**', (route) => {
    if (route.request().url().endsWith('/document'))
      return json(route, 200, { url: '/api/signatures/download/j-1' })
    if (route.request().url().includes('/download/'))
      return route.fulfill({ status: 200, contentType: 'application/pdf', body: pdf() })
    if (route.request().method() === 'POST') {
      calls.push({ url: route.request().url(), body: route.request().postDataJSON() })
      return json(route, 200, { status: 'completed' })
    }
    return json(route, 200, { sent: [], to_sign: [REQUEST], can_send: false })
  })
  await page.goto('/signatures')
  await page.getByTestId('signature').locator('.record').click()
  await page.getByTestId('signature-sign').click()
  await expect(page.getByTestId('pdf')).toBeVisible()
  await expect(page.getByText('Encore 2 champs à remplir.')).toBeVisible()
  await page.getByTestId('sign-next').click()
  await page.getByTestId('signature-field-input').fill('Lu et aprouvé')
  await page.getByTestId('sign-value-done').click()
  // Une mention mal recopiée ne compte pas.
  await expect(page.getByText('Encore 2 champs à remplir.')).toBeVisible()
  await page.getByTestId('sign-next').click()
  await page.getByTestId('signature-field-input').fill('Lu et approuvé')
  await page.getByTestId('sign-value-done').click()
  await page.getByTestId('sign-next').click()
  await draw(page)
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/sign-room-${test.info().project.name}.png`,
    })
  await page.getByTestId('sign-finish').click()
  await expect(page.getByTestId('signature-consent')).toContainText(DIGEST)
  await expect(page.getByTestId('signature-confirm')).toBeDisabled()
  await page.getByTestId('signature-agree').check()
  await page.getByTestId('signature-confirm').click()
  await expect.poll(() => calls.length).toBe(1)
  expect(calls[0]?.url).toContain('/api/signatures/r-1/sign')
  expect(calls[0]?.body).toMatchObject({ consent: true, document_sha256: DIGEST })
  const body = calls[0]?.body as { values: Record<string, string> } | undefined
  expect(body?.values['f-1']).toBe('Lu et approuvé')
  expect(body?.values['f-2']).toMatch(/^\d+,\d+( \d+,\d+)+$/)
  await noOverflow(page)
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/signatures-${test.info().project.name}.png`,
      fullPage: true,
    })
})

test('signed while others have not: the sheet says so and opens my own copy', async ({ page }) => {
  await page.route('**/api/me', (route) =>
    json(route, 200, {
      name: 'Eli Fictif',
      roles: ['employee'],
      permissions: ['signatures.use'],
      functions: [],
      capacities: [],
      passkey: false,
      department: null,
      job_title: null,
    }),
  )
  const waiting = {
    ...REQUEST,
    my_status: 'signed',
    can_sign: false,
    signers: [
      { name: 'Eli Fictif', external: false, status: 'signed', signed_at: '2026-11-18T11:00:00Z' },
      { name: 'Rose Fictive', external: false, status: 'to_sign', signed_at: null },
    ],
  }
  await page.route('**/api/signatures', (route) =>
    json(route, 200, { sent: [], to_sign: [waiting], can_send: false }),
  )
  await page.goto('/signatures')
  await page.getByTestId('signature').locator('.record').click()
  await expect(page.getByTestId('signature-waiting')).toContainText('Rose Fictive')
  await expect(page.getByTestId('signature-waiting')).not.toContainText('Eli Fictif')
  await expect(page.getByRole('button', { name: 'Voir les signatures déjà posées' })).toBeVisible()
  await noOverflow(page)
})

test('an external signer gets a code and signs from the personal link', async ({ page }) => {
  const token = 'T'.repeat(43)
  const calls: { url: string; body: unknown }[] = []
  await page.route(`**/api/sign/${token}/document`, (route) =>
    route.fulfill({ status: 200, contentType: 'application/pdf', body: pdf() }),
  )
  await page.route(new RegExp(`/api/sign/${token}(/(code|sign|decline))?$`), (route) => {
    if (route.request().method() === 'POST') {
      calls.push({ url: route.request().url(), body: route.request().postDataJSON() })
      return json(route, 200, { status: 'code_sent' })
    }
    return json(route, 200, {
      title: 'Contrat de prestation',
      message: null,
      sender: 'Fia Finance',
      signer: 'Ana Externe',
      status: 'in_progress',
      my_status: 'to_sign',
      document_sha256: DIGEST,
      consent: REQUEST.consent,
      fields: [],
    })
  })
  await page.goto(`/signer/${token}`)
  await expect(page.getByTestId('external-request')).toContainText('Ana Externe')
  await page.getByTestId('external-open').click()
  await expect(page.getByTestId('pdf')).toBeVisible()
  await page.getByTestId('sign-finish').click()
  await page.getByTestId('external-code').click()
  await page.getByTestId('signature-agree').check()
  await expect(page.getByTestId('signature-confirm')).toBeDisabled()
  await page.getByTestId('external-code-input').fill('123456')
  await page.getByTestId('signature-confirm').click()
  await expect.poll(() => calls.length).toBe(2)
  expect(calls[1]?.url).toContain(`/api/sign/${token}/sign`)
  expect(calls[1]?.body).toEqual({
    code: '123456',
    consent: true,
    document_sha256: DIGEST,
    values: {},
  })
  await noOverflow(page)
})

test('a third party verifies a signed document by its code', async ({ page }) => {
  await page.route('**/api/verify/**', (route) =>
    json(route, 200, {
      title: 'Contrat de prestation',
      status: 'completed',
      sealed: true,
      signed_document_sha256: 'b'.repeat(64),
      signers: [{ name: 'Eli Fictif', external: false, status: 'signed', signed_at: null }],
    }),
  )
  await page.goto('/verifier')
  await page.getByTestId('verify-code').fill('ABCD-EFGH-JKMN-PQRS')
  await page.getByRole('button', { name: 'Vérifier' }).click()
  await expect(page.getByTestId('verify-result')).toContainText('Signé et scellé')
  await expect(page.getByTestId('verify-result')).toContainText('b'.repeat(64))
})

test('the sender uploads a Word file, then places the signature on the page', async ({ page }) => {
  await session(page)
  const calls: unknown[] = []
  const stored = { name: 'contrat.pdf', size_bytes: 10, uploaded_at: '2026-11-18T10:00:00Z' }
  await page.route('**/api/directory', (route) =>
    json(route, 200, {
      people: [{ user_id: 'u-2', given_name: 'Eli', family_name: 'Fictif', functions: [] }],
    }),
  )
  await page.route('**/api/files', (route) =>
    json(route, 201, { ...stored, id: 'word-1', name: 'contrat.docx', kind: 'docx' }),
  )
  await page.route('**/api/files/pdf-1/link', (route) =>
    json(route, 200, { url: '/api/files/download/j-1', expires_at: '2026-11-18T10:01:00Z' }),
  )
  await page.route('**/api/files/download/j-1', (route) =>
    route.fulfill({ status: 200, contentType: 'application/pdf', body: pdf() }),
  )
  await page.route('**/api/signatures**', (route) => {
    if (route.request().method() === 'POST') {
      calls.push(route.request().postDataJSON())
      return json(route, 201, REQUEST)
    }
    return json(route, 200, { sent: [], to_sign: [], can_send: true })
  })
  await page.route('**/api/signatures/prepare/word-1', (route) =>
    json(route, 200, { ...stored, id: 'pdf-1', kind: 'pdf' }),
  )
  await page.goto('/signatures')
  await page.getByTestId('signature-new').click()
  await page.getByTestId('signature-file').setInputFiles({
    name: 'contrat.docx',
    mimeType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    buffer: Buffer.from('PK'),
  })
  // Le nom du document vient du fichier.
  await expect(page.locator('input[name=title]')).toHaveValue('contrat')
  await page.getByTestId('send-next').click()
  await page.getByTestId('signature-person').selectOption('u-2')
  await page.getByTestId('send-next').click()
  await expect(page.getByTestId('pdf')).toBeVisible()
  await expect(page.getByText('Posez une signature pour Eli Fictif.')).toBeVisible()
  await page.getByTestId('place-signature').click()
  const spot = page.getByTestId('placed-spot')
  const before = await spot.boundingBox()
  if (!before) throw new Error('champ absent')
  await page.mouse.move(before.x + 20, before.y + 10)
  await page.mouse.down()
  await page.mouse.move(before.x + 80, before.y + 60, { steps: 4 })
  await page.mouse.up()
  const after = await spot.boundingBox()
  expect(after?.x).toBeGreaterThan(before.x + 50)
  expect(after?.y).toBeGreaterThan(before.y + 40)
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/send-room-${test.info().project.name}.png`,
    })
  await page.getByRole('button', { name: "C'est bon" }).click()
  await page.getByTestId('signature-send-submit').click()
  await expect.poll(() => calls.length).toBe(1)
  expect(calls[0]).toMatchObject({
    title: 'contrat',
    file_id: 'pdf-1',
    signers: [
      {
        user_id: 'u-2',
        fields: [{ label: 'Signature', kind: 'signature', place: { page: 1, width: 0.3 } }],
      },
    ],
  })
  await noOverflow(page)
})

test('a field can be for everyone, and the sender writes their own before sending', async ({
  page,
}) => {
  await session(page)
  const calls: { signers: { fields: unknown[] }[]; sender_fields: unknown[] }[] = []
  const id = (n: number) => `00000000-0000-4000-8000-00000000000${n}`
  await page.route('**/api/directory', (route) =>
    json(route, 200, {
      people: [
        { user_id: id(1), given_name: 'Ana', family_name: 'Fictive', functions: [] },
        { user_id: id(2), given_name: 'Eli', family_name: 'Fictif', functions: [] },
      ],
    }),
  )
  await page.route('**/api/files/*/link', (route) =>
    json(route, 200, { url: '/api/files/download/j-1', expires_at: '2026-11-18T10:01:00Z' }),
  )
  await page.route('**/api/files/download/j-1', (route) =>
    route.fulfill({ status: 200, contentType: 'application/pdf', body: pdf() }),
  )
  await page.route('**/api/signatures**', (route) => {
    if (route.request().method() === 'POST') {
      calls.push(route.request().postDataJSON())
      return json(route, 201, REQUEST)
    }
    return json(route, 200, { sent: [], to_sign: [], can_send: true })
  })
  // Un acte créé par Jini arrive avec ses deux parties déjà choisies.
  await page.goto(`/signatures#document=${id(9)}&title=Acte&signers=${id(1)},${id(2)}`)
  await expect(page.getByTestId('signature-person')).toHaveCount(2)
  // Chacun signe une seule fois : une personne déjà choisie ne se choisit plus ailleurs.
  const persons = page.getByTestId('signature-person')
  await expect(persons.nth(1).locator(`option[value="${id(1)}"]`)).toBeDisabled()
  await expect(persons.nth(0).locator(`option[value="${id(1)}"]`)).toBeEnabled()
  await page.getByTestId('send-next').click()
  await expect(page.getByTestId('pdf')).toBeVisible()
  const target = page.getByTestId('place-signer')
  await target.selectOption({ label: 'Pour tous' })
  await page.getByTestId('place-signature').click()
  await page.getByTestId('place-signing_date').click()
  await expect(page.getByTestId('placed-spot')).toHaveCount(4)
  await target.selectOption({ label: "Moi, avant l'envoi" })
  await expect(page.getByTestId('place-signature')).toHaveCount(0)
  await page.getByTestId('place-other').selectOption('amount')
  // Sans valeur, la demande ne part pas.
  await page.getByRole('button', { name: "C'est bon" }).click()
  await expect(page.getByTestId('signature-send-submit')).toBeDisabled()
  await page.getByTestId('placed-spot').last().press('Enter')
  await page.getByTestId('sender-value').fill('1500')
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/send-all-${test.info().project.name}.png`,
    })
  await page.getByRole('button', { name: "C'est bon" }).click()
  await page.getByTestId('signature-send-submit').click()
  await expect.poll(() => calls.length).toBe(1)
  expect(calls[0]?.signers).toMatchObject([
    { user_id: id(1), fields: [{ kind: 'signature' }, { kind: 'signing_date' }] },
    { user_id: id(2), fields: [{ kind: 'signature' }, { kind: 'signing_date' }] },
  ])
  expect(calls[0]?.sender_fields).toMatchObject([{ kind: 'amount', value: '1500' }])
  await noOverflow(page)
})

test('a document I have signed leaves the list to sign', async ({ page }) => {
  await session(page)
  const signed = { ...REQUEST, id: 'r-2', my_status: 'signed', can_sign: false }
  await page.route('**/api/signatures**', (route) =>
    json(route, 200, { sent: [], to_sign: [REQUEST, signed], can_send: false }),
  )
  await page.goto('/signatures')
  await expect(page.getByTestId('to-sign').getByTestId('signature')).toHaveCount(1)
  await expect(page.getByTestId('followed').getByTestId('signature')).toHaveCount(1)
})
