// Signature électronique (SPEC §6.H), API simulée : un salarié signe après consentement ; un
// signataire externe reçoit un code et signe depuis son lien ; un tiers vérifie un document par
// son code. Les règles (ordre, code, scellement, copies, périmètre) sont vérifiées par
// test_signatures.py.
import { expect, test, type Page, type Route } from '@playwright/test'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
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
    if (route.request().method() === 'POST') {
      calls.push({ url: route.request().url(), body: route.request().postDataJSON() })
      return json(route, 200, { status: 'completed' })
    }
    return json(route, 200, { sent: [], to_sign: [REQUEST], can_send: false })
  })
  await page.goto('/signatures')
  await page.getByTestId('signature-sign').click()
  await expect(page.getByTestId('signature-consent')).toContainText(DIGEST)
  await expect(page.getByTestId('signature-confirm')).toBeDisabled()
  await page.getByTestId('signature-agree').check()
  // Le champ à remplir est obligatoire : on ne signe qu'une fois la mention recopiée.
  await expect(page.getByTestId('signature-confirm')).toBeDisabled()
  await page.getByTestId('signature-field-input').fill('Lu et approuvé')
  // Signature dessinée à la souris (ou au doigt sur téléphone).
  const pad = await page.getByTestId('signature-pad').boundingBox()
  if (pad) {
    await page.mouse.move(pad.x + 20, pad.y + 60)
    await page.mouse.down()
    await page.mouse.move(pad.x + 120, pad.y + 30, { steps: 5 })
    await page.mouse.move(pad.x + 200, pad.y + 90, { steps: 5 })
    await page.mouse.up()
  }
  await page.getByTestId('signature-confirm').click()
  await expect.poll(() => calls.length).toBe(1)
  expect(calls[0]?.url).toContain('/api/signatures/r-1/sign')
  expect(calls[0]?.body).toMatchObject({
    consent: true,
    document_sha256: DIGEST,
    values: { 'f-1': 'Lu et approuvé' },
  })
  const sent = calls[0]?.body as { drawing: number[][][] | null } | undefined
  const drawing = sent?.drawing
  expect(drawing?.[0]?.length ?? 0).toBeGreaterThan(2)
  await noOverflow(page)
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/signatures-${test.info().project.name}.png`,
      fullPage: true,
    })
})

test('an external signer gets a code and signs from the personal link', async ({ page }) => {
  const token = 'T'.repeat(43)
  const calls: { url: string; body: unknown }[] = []
  await page.route(`**/api/sign/${token}**`, (route) => {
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
  await page.getByTestId('external-code').click()
  await page.getByTestId('external-code-input').fill('123456')
  await page.getByTestId('external-agree').check()
  await page.getByTestId('external-sign').click()
  await expect.poll(() => calls.length).toBe(2)
  expect(calls[1]?.url).toContain(`/api/sign/${token}/sign`)
  expect(calls[1]?.body).toEqual({
    code: '123456',
    consent: true,
    document_sha256: DIGEST,
    values: {},
    drawing: null,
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

test('the sender defines a field for a signer', async ({ page }) => {
  await session(page)
  const calls: unknown[] = []
  await page.route('**/api/directory', (route) =>
    json(route, 200, {
      people: [{ user_id: 'u-2', given_name: 'Eli', family_name: 'Fictif', functions: [] }],
    }),
  )
  await page.route('**/api/files', (route) =>
    json(route, 201, {
      id: 'file-1',
      name: 'contrat.pdf',
      kind: 'pdf',
      size_bytes: 10,
      uploaded_at: '2026-11-18T10:00:00Z',
    }),
  )
  await page.route('**/api/signatures**', (route) => {
    if (route.request().method() === 'POST') {
      calls.push(route.request().postDataJSON())
      return json(route, 201, REQUEST)
    }
    return json(route, 200, { sent: [], to_sign: [], can_send: true })
  })
  await page.goto('/signatures')
  const form = page.getByTestId('signature-send')
  await form.locator('input[name=title]').fill('Contrat de prestation')
  await page.getByTestId('signature-file').setInputFiles({
    name: 'contrat.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from('%PDF-1.4'),
  })
  await page.getByTestId('signature-person').selectOption('u-2')
  await page.getByTestId('signature-add-field').click()
  const field = page.getByTestId('signature-field')
  await field.locator('input').first().fill('Mention')
  await field.getByTestId('signature-field-kind').selectOption('mention')
  await field.getByPlaceholder('Texte exact (ex. Lu et approuvé)').fill('Lu et approuvé')
  await page.getByTestId('signature-send-submit').click()
  await expect.poll(() => calls.length).toBe(1)
  expect(calls[0]).toMatchObject({
    title: 'Contrat de prestation',
    file_id: 'file-1',
    signers: [
      {
        user_id: 'u-2',
        fields: [{ label: 'Mention', kind: 'mention', required: true, expected: 'Lu et approuvé' }],
      },
    ],
  })
  await noOverflow(page)
})

test('the sender has Jini fill a template instead of uploading a PDF', async ({ page }) => {
  await session(page)
  const calls: { url: string; body: unknown }[] = []
  await page.route('**/api/directory', (route) =>
    json(route, 200, {
      people: [{ user_id: 'u-2', given_name: 'Eli', family_name: 'Fictif', functions: [] }],
    }),
  )
  await page.route('**/api/documents/templates', (route) =>
    json(route, 200, {
      templates: [
        {
          key: 'decision_minutes',
          title: 'Procès-verbal de décision',
          source: 'decision',
          variables: ['decision_title'],
          body: '{{ decision_title }}',
          validated: false,
          version: 0,
        },
      ],
    }),
  )
  await page.route('**/api/decisions', (route) =>
    json(route, 200, {
      decisions: [
        {
          id: 'd-1',
          decided_on: '2026-11-18',
          title: 'Assemblée annuelle',
          summary: 'Comptes approuvés',
          capital_movement_id: null,
          capital_outcome: null,
          recorded_by: 'Pia',
          effective: true,
          can_confirm: false,
        },
      ],
    }),
  )
  await page.route('**/api/capital', (route) => json(route, 200, { movements: [], positions: [] }))
  await page.route('**/api/documents/generate', (route) => {
    calls.push({ url: route.request().url(), body: route.request().postDataJSON() })
    return json(route, 201, { file_id: 'gen-1', name: 'PV.pdf', provisional: true })
  })
  await page.route('**/api/signatures**', (route) => {
    if (route.request().method() === 'POST') {
      calls.push({ url: route.request().url(), body: route.request().postDataJSON() })
      return json(route, 201, REQUEST)
    }
    return json(route, 200, { sent: [], to_sign: [], can_send: true })
  })
  await page.goto('/signatures')
  const form = page.getByTestId('signature-send')
  await form.locator('input[name=title]').fill('PV de l’assemblée')
  await page.getByTestId('signature-mode-template').check()
  await page.getByTestId('signature-template').selectOption('decision_minutes')
  await page.getByTestId('signature-source').selectOption('d-1')
  await expect(form).toContainText('PROVISOIRE')
  await page.getByTestId('signature-person').selectOption('u-2')
  await page.getByTestId('signature-send-submit').click()
  await expect.poll(() => calls.length).toBe(2)
  expect(calls[0]?.body).toEqual({ key: 'decision_minutes', source_id: 'd-1' })
  expect(calls[1]?.body).toMatchObject({ file_id: 'gen-1', title: 'PV de l’assemblée' })
})

// PDF d'une page, minimal mais valide (table des objets comprise), pour l'aperçu.
function onePagePdf(): Buffer {
  const objects = [
    '<</Type/Catalog/Pages 2 0 R>>',
    '<</Type/Pages/Kids[3 0 R]/Count 1>>',
    '<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Resources<<>>/Contents 4 0 R>>',
    '<</Length 0>>stream\n\nendstream',
  ]
  let out = '%PDF-1.4\n'
  const offsets = objects.map((body, i) => {
    const at = out.length
    out += `${i + 1} 0 obj\n${body}\nendobj\n`
    return at
  })
  const xref = out.length
  out += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`
  out += offsets.map((o) => `${String(o).padStart(10, '0')} 00000 n \n`).join('')
  out += `trailer\n<</Size ${objects.length + 1}/Root 1 0 R>>\nstartxref\n${xref}\n%%EOF\n`
  return Buffer.from(out, 'latin1')
}

test('the sender places a field and the signature on the PDF page', async ({ page }) => {
  await session(page)
  const calls: Record<string, unknown>[] = []
  await page.route('**/api/directory', (route) =>
    json(route, 200, {
      people: [{ user_id: 'u-2', given_name: 'Eli', family_name: 'Fictif', functions: [] }],
    }),
  )
  await page.route('**/api/files', (route) =>
    json(route, 201, {
      id: 'file-1',
      name: 'contrat.pdf',
      kind: 'pdf',
      size_bytes: 10,
      uploaded_at: '2026-11-18T10:00:00Z',
    }),
  )
  await page.route('**/api/signatures**', (route) => {
    if (route.request().method() === 'POST') {
      calls.push(route.request().postDataJSON())
      return json(route, 201, REQUEST)
    }
    return json(route, 200, { sent: [], to_sign: [], can_send: true })
  })
  await page.goto('/signatures')
  await page.getByTestId('signature-send').locator('input[name=title]').fill('Bail')
  await page.getByTestId('signature-file').setInputFiles({
    name: 'contrat.pdf',
    mimeType: 'application/pdf',
    buffer: onePagePdf(),
  })
  await page.getByTestId('signature-person').selectOption('u-2')
  await page.getByTestId('signature-add-field').click()
  // Le type propose l'intitulé : rien à taper pour un champ courant.
  await page.getByTestId('signature-field-kind').selectOption('address')
  await expect(page.getByTestId('signature-field').locator('input').first()).toHaveValue('Adresse')

  await page.getByTestId('signature-placement').locator('summary').click()
  const sheet = page.getByTestId('pdf-page')
  await expect(sheet).toHaveCount(1)
  await sheet.click({ position: { x: 100, y: 100 } })
  await page.getByTestId('pdf-placer-item').selectOption({ index: 1 })
  await sheet.click({ position: { x: 150, y: 300 } })
  await expect(page.getByTestId('pdf-box')).toHaveCount(2)

  await page.getByTestId('signature-send-submit').click()
  await expect.poll(() => calls.length).toBe(1)
  const [signer] = calls[0].signers as Record<string, unknown>[]
  expect(signer.signature_box).toMatchObject({ page: 0, width: 0.3, height: 0.08 })
  expect(signer.fields).toMatchObject([
    { label: 'Adresse', kind: 'address', placement: { page: 0, width: 0.28 } },
  ])
  await noOverflow(page)
})

test('fields for the sender and for every signer; zones dragged and resized', async ({ page }) => {
  await session(page)
  const calls: Record<string, unknown>[] = []
  await page.route('**/api/directory', (route) =>
    json(route, 200, {
      people: [
        { user_id: 'u-2', given_name: 'Eli', family_name: 'Fictif', functions: [] },
        { user_id: 'u-3', given_name: 'Noa', family_name: 'Exemple', functions: [] },
      ],
    }),
  )
  await page.route('**/api/files', (route) =>
    json(route, 201, {
      id: 'file-1',
      name: 'bail.pdf',
      kind: 'pdf',
      size_bytes: 10,
      uploaded_at: '2026-11-18T10:00:00Z',
    }),
  )
  await page.route('**/api/signatures**', (route) => {
    if (route.request().method() === 'POST') {
      calls.push(route.request().postDataJSON())
      return json(route, 201, REQUEST)
    }
    return json(route, 200, { sent: [], to_sign: [], can_send: true })
  })
  await page.goto('/signatures')
  await page.getByTestId('signature-send').locator('input[name=title]').fill('Bail')
  await page.getByTestId('signature-file').setInputFiles({
    name: 'bail.pdf',
    mimeType: 'application/pdf',
    buffer: onePagePdf(),
  })
  await page.getByTestId('signature-person').selectOption('u-2')
  await page.getByTestId('signature-add-signer').click()
  await page.getByTestId('signature-person').nth(1).selectOption('u-3')
  // Un montant que l'émetteur remplit lui-même, et un nom écrit par Jini pour chaque signataire.
  const editor = page.getByTestId('signature-fields-editor')
  await editor.getByRole('button', { name: '+ Montant' }).click()
  await editor.getByRole('button', { name: '+ Nom' }).click()
  await page.getByTestId('signature-field-owner').first().selectOption('me')
  await page.getByTestId('signature-field-value').fill('1500000')

  await page.getByTestId('signature-placement').locator('summary').click()
  const sheet = page.getByTestId('pdf-page')
  await expect(sheet).toHaveCount(1)
  await sheet.click({ position: { x: 60, y: 60 } })
  const box = page.getByTestId('pdf-box').first()
  const before = await box.boundingBox()
  if (!before) throw new Error('zone absente')
  // Glisser la zone, puis l'agrandir par son coin.
  await page.mouse.move(before.x + 10, before.y + before.height / 2)
  await page.mouse.down()
  await page.mouse.move(before.x + 70, before.y + before.height / 2 + 40, { steps: 5 })
  await page.mouse.up()
  const handle = await page.getByTestId('pdf-box-resize').first().boundingBox()
  if (!handle) throw new Error('poignée absente')
  await page.mouse.move(handle.x + 7, handle.y + 7)
  await page.mouse.down()
  await page.mouse.move(handle.x + 40, handle.y + 30, { steps: 5 })
  await page.mouse.up()
  await expect(page.getByTestId('pdf-box')).toHaveCount(1)

  await page.getByTestId('signature-send-submit').click()
  await expect.poll(() => calls.length).toBe(1)
  const body = calls[0] as {
    sender_fields: unknown[]
    signers: { fields: unknown[]; signature_box: { x: number; width: number } | null }[]
  }
  expect(body.sender_fields).toMatchObject([
    { label: 'Montant', kind: 'amount', value: '1500000', placement: null },
  ])
  // « Pour tous les signataires » : chacun reçoit son champ nom.
  expect(body.signers.map((s) => s.fields)).toMatchObject([
    [{ label: 'Nom et prénom', kind: 'full_name' }],
    [{ label: 'Nom et prénom', kind: 'full_name' }],
  ])
  const placed = body.signers[0]?.signature_box
  expect(placed?.x).toBeGreaterThan(0.05)
  expect(placed?.width).toBeGreaterThan(0.3)
  await noOverflow(page)
})
