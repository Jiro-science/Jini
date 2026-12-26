// Joindre un fichier de la même façon partout, et le clavier du téléphone (#242, points 6, 9, 11 et
// 12), API simulée. Les contrôles des fichiers sont vérifiés par test_files.py.
import { expect, test, type Page } from '@playwright/test'

import { nextStep } from './forms.ts'
import { ACCOUNT, OVERVIEW, signIn } from './messaging.ts'

const PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
  'base64',
)
const photo = { name: 'recu.png', mimeType: 'image/png', buffer: PNG }
const pdf = { name: 'facture.pdf', mimeType: 'application/pdf', buffer: Buffer.alloc(1_200_000) }

async function open(page: Page, path: string, permissions: string[], answers: object = {}) {
  await signIn(page, OVERVIEW)
  await page.route('**/api/me', (route) =>
    route.fulfill({ json: { ...ACCOUNT, permissions: [...ACCOUNT.permissions, ...permissions] } }),
  )
  for (const [url, json] of Object.entries(answers))
    await page.route(`**/api/${url}`, (route) => route.fulfill({ json }))
  await page.goto(path)
}

async function expense(page: Page) {
  await open(page, '/expenses#nouvelle', ['expenses.submit'], {
    expenses: {
      expenses: [],
      categories: [{ id: 'c-1', name: 'Transport' }],
      departments: [{ id: 'd-1', name: 'Direction' }],
      can_manage_categories: false,
    },
  })
  await page.getByTestId('start-paid').click()
}

async function shot(page: Page, name: string) {
  if (!process.env.JINI_SCREENSHOTS) return
  for (const theme of ['dark', 'light'] as const) {
    await page.emulateMedia({ colorScheme: theme })
    await page.waitForTimeout(400)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/${name}-${test.info().project.name}-${theme}.png`,
    })
  }
}

/** Au téléphone, les boutons attendus ; à l'ordinateur, un seul et le cadre où déposer. */
async function ways(page: Page, id: string, expected: string[]) {
  const phone = test.info().project.name === 'telephone'
  for (const way of ['camera', 'photos', 'document'])
    await expect(page.getByTestId(`${id}-${way}-button`)).toHaveCount(
      phone && expected.includes(way) ? 1 : 0,
    )
  await expect(page.getByTestId(`${id}-button`)).toHaveCount(phone ? 0 : 1)
}

/** Le clavier couvre le bas de l'écran sans changer la hauteur de la page. */
async function keyboard(page: Page, height: number) {
  await page.evaluate((covered) => {
    const view = window.visualViewport
    if (!view) return
    Object.defineProperty(view, 'height', {
      configurable: true,
      get: () => window.innerHeight - covered,
    })
    view.dispatchEvent(new Event('resize'))
  }, height)
}

test('the receipt: three ways on a phone, one button on a computer', async ({ page }) => {
  await expense(page)
  await ways(page, 'expense-files', ['camera', 'photos', 'document'])
  await shot(page, 'depense')
  if (test.info().project.name === 'telephone') {
    await expect(page.getByTestId('expense-files-camera')).toHaveAttribute('capture', 'environment')
    // Appareil photo et Photos : des images seulement, donc pas le gestionnaire de fichiers.
    for (const way of ['camera', 'photos'])
      await expect(page.getByTestId(`expense-files-${way}`)).toHaveAttribute(
        'accept',
        'image/jpeg,image/png,image/heic',
      )
    // Centrés, même quand un libellé passe sur deux lignes.
    const off = await page.locator('.file-ways button').evaluateAll((all) =>
      all.map((button) => {
        const [frame, icon] = [button, button.children[0] as Element].map((e) =>
          e.getBoundingClientRect(),
        ) as [DOMRect, DOMRect]
        return Math.abs(frame.x + frame.width / 2 - (icon.x + icon.width / 2))
      }),
    )
    for (const distance of off) expect(distance).toBeLessThan(1)
  }
})

test('a joined file shows its size, and is replaced or removed', async ({ page }) => {
  await expense(page)
  await page.getByTestId('expense-files').setInputFiles([photo, pdf])
  const joined = page.getByTestId('file-joined')
  await expect(joined).toHaveCount(2)
  // Dessinée pour de bon : la CSP refuse une image « blob: ».
  await expect(joined.nth(0).getByTestId('file-preview')).toHaveAttribute('data-drawn', '')
  await expect(joined.nth(1)).toContainText('facture.pdf')
  await expect(joined.nth(1)).toContainText('1,2 Mo · PDF')
  await shot(page, 'depense-jointe')

  await joined.nth(1).getByTestId('file-remove').click()
  await expect(joined).toHaveCount(1)
  const picking = page.waitForEvent('filechooser')
  await joined.getByTestId('file-replace').click()
  // Tout de suite le choix ; tant que rien n'est pris, l'ancien fichier reste.
  await expect(joined).toContainText('recu.png')
  await (await picking).setFiles(pdf)
  await expect(joined).toHaveCount(1)
  await expect(joined).toContainText('facture.pdf')
  await joined.getByTestId('file-remove').click()
  await expect(joined).toHaveCount(0)
  await ways(page, 'expense-files', ['camera', 'photos', 'document'])
})

test('a receipt that does not leave says so, and nothing is lost', async ({ page }) => {
  await expense(page)
  await page.route('**/api/files', (route) => route.abort())
  let submitted = 0
  await page.route('**/api/expenses', (route) => {
    if (route.request().method() === 'POST') submitted += 1
    return route.fallback()
  })
  await page.getByTestId('expense-files').setInputFiles(photo)
  await page.locator('input[name=amount]').fill('4000')
  await nextStep(page)
  await page.locator('input[name=description]').fill('Taxi')
  await page.locator('input[name=rationale]').fill('Rendez-vous')
  await nextStep(page)
  await page.getByRole('button', { name: 'Enregistrer' }).click()
  await expect(page.getByTestId('expense-unsent')).toBeInViewport()
  expect(submitted).toBe(0)
  await expect(page.locator('input[name=description]')).toHaveValue('Taxi')
})

test('a file dropped in the frame is joined', async ({ page, isMobile }) => {
  test.skip(isMobile)
  await expense(page)
  const frame = page.locator('.file-drop')
  await frame.evaluate((element) => {
    const transfer = new DataTransfer()
    transfer.items.add(new File(['%PDF-1.4'], 'depose.pdf', { type: 'application/pdf' }))
    for (const type of ['dragover', 'drop']) {
      const event = new DragEvent(type, { bubbles: true, cancelable: true })
      Object.defineProperty(event, 'dataTransfer', { value: transfer })
      element.dispatchEvent(event)
    }
  })
  await expect(page.getByTestId('file-joined')).toContainText('depose.pdf')
})

test('no keyboard by itself; once open, it hides neither the amount nor « Continue »', async ({
  page,
}) => {
  test.skip(test.info().project.name !== 'telephone')
  await expense(page)
  const amount = page.locator('input[name=amount]')
  await expect(amount).toBeVisible()
  await expect(amount).not.toBeFocused()

  await amount.tap()
  await page.keyboard.type('45000')
  await keyboard(page, 380)
  const visible = (await page.evaluate(() => window.innerHeight)) - 380
  const next = page.getByTestId('step-next')
  const bottom = async () => {
    const box = await next.boundingBox()
    return box ? box.y + box.height : Infinity
  }
  // Juste au-dessus du clavier.
  await expect.poll(bottom).toBeLessThanOrEqual(visible)
  expect(await bottom()).toBeGreaterThan(visible - 40)
  const field = await amount.boundingBox()
  expect(field && field.y >= 0 && field.y + field.height <= visible).toBe(true)
  await shot(page, 'clavier')

  await keyboard(page, 0)
  await expect(page.locator('dialog[open]')).not.toHaveAttribute('data-keyboard')
})

test('on a computer the amount is ready to be typed', async ({ page, isMobile }) => {
  test.skip(isMobile)
  await expense(page)
  await expect(page.locator('input[name=amount]')).toBeFocused()
})

test('the vault asks for its document, one at a time', async ({ page }) => {
  await open(page, '/coffre-fort', ['vault.use', 'vault.manage'], {
    vault: {
      documents: [],
      can_add: true,
      categories: ['contract'],
      roles: ['president'],
      departments: [],
      people: [],
      suggested: { contract: ['president'] },
      sensitive_by_default: [],
      alert_days: 30,
    },
  })
  await page.getByTestId('vault-new').click()
  await ways(page, 'vault-file', ['camera', 'photos', 'document'])
  await shot(page, 'coffre')
  await page.locator('input[name=title]').fill('Bail')
  await page.getByTestId('vault-add').locator('button[type=submit]').click()
  // Sans fichier, rien ne part, et le navigateur dit pourquoi.
  expect(
    await page.locator('.file-missing').evaluate((e: HTMLInputElement) => e.validationMessage),
  ).toBe('Choisissez un fichier.')
  await page.getByTestId('vault-file').setInputFiles(pdf)
  await expect(page.getByTestId('file-joined')).toHaveCount(1)
  await expect(page.getByTestId('vault-file-more')).toHaveCount(0)
})

test('a profile picture comes from the camera or the gallery', async ({ page }) => {
  await open(page, '/account', ['files.upload'])
  await ways(page, 'photo-file', ['camera', 'photos'])
  await shot(page, 'photo')
})

test('a template is a Word document only', async ({ page }) => {
  await open(page, '/modeles', ['templates.manage'], {
    templates: { templates: [], can_manage: true },
  })
  await page.getByTestId('template-new').click()
  await ways(page, 'template-file', ['document'])
})

test('the link that opens a new expense works once', async ({ page }) => {
  await expense(page)
  await expect(page.getByTestId('expense-files')).toBeAttached()
  await expect(page).toHaveURL(/\/expenses$/)
  await page.reload()
  await expect(page.getByTestId('expense-new')).toBeVisible()
  await expect(page.getByTestId('expense-files')).toHaveCount(0)
})

test('francs have no cents, euros do', async ({ page }) => {
  await expense(page)
  const amount = page.locator('input[name=amount]')
  const valid = () => amount.evaluate((field: HTMLInputElement) => field.validity.valid)
  await amount.fill('10,55')
  expect(await valid()).toBe(false)
  await expect(amount).toHaveAttribute('title', /centimes/)
  await page.getByRole('radio', { name: 'EUR' }).check({ force: true })
  expect(await valid()).toBe(true)
})
