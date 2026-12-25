// Demande de dépense (SPEC §6.C, #249), sans rien simuler : trois personnes, du premier clic à la
// clôture. Les règles et le périmètre sont vérifiés par test_expense_requests.py.
import { expect, test, type Page } from '@playwright/test'

import { choose, nextStep } from '../forms.ts'
import { person } from './people.ts'

const PDF = Buffer.from('%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF')

async function open(page: Page, title: string) {
  await page.goto('/expenses#demandes')
  await page.reload()
  await page.getByTestId('request').filter({ hasText: title }).first().getByRole('button').click()
  return page.getByTestId('request-sheet')
}

test('an advance goes from the request to the closing', async ({ browser }, info) => {
  test.setTimeout(180_000)
  const title = `Mission ${info.project.name} ${Date.now()}`
  const employee = await person(browser, 'salarie')
  const head = await person(browser, 'chef-pole')
  const finance = await person(browser, 'finance')

  // L'employé demande ; il voit aussitôt ce qui restera au budget.
  await employee.goto('/expenses#demander')
  const form = employee.getByTestId('request-submit')
  await form.locator('input[name=amount]').fill('20 000')
  await expect(employee.getByTestId('request-room')).toBeVisible()
  await form.locator('input[name=description]').fill(title)
  await choose(form, 'nature', 'current')
  await form.locator('input[name=rationale]').fill('Rencontrer les chauffeurs')
  const today = new Date().toISOString().slice(0, 10)
  await form.locator('input[name=wanted_on]').fill(today)
  await form.locator('input[name=category]').first().check()
  await nextStep(employee)
  await choose(form, 'funding', 'advance')
  await nextStep(employee)
  await employee.getByTestId('request-save').click()
  await expect(form).toBeHidden()

  // Le responsable accorde.
  await open(head, title)
  await head.getByTestId('request-approve').click()
  await expect(head.getByTestId('request-track')).toHaveAttribute('data-done', '2')

  // La finance verse l'avance.
  await open(finance, title)
  await finance.getByTestId('request-pay').click()
  await finance.getByTestId('request-part-confirm').click()
  await expect(finance.getByTestId('request-payment')).toHaveAttribute('data-status', 'paid')

  // L'employé justifie moins que reçu.
  const sheet = await open(employee, title)
  await employee.getByTestId('request-justify').click()
  await sheet.locator('input[name=spent]').fill('15 000')
  await employee
    .getByTestId('request-justify-files')
    .setInputFiles({ name: 'recu.pdf', mimeType: 'application/pdf', buffer: PDF })
  await employee.getByTestId('request-justify-confirm').click()
  await expect(employee.getByTestId('request-to-return')).toBeVisible()

  // Le reste est rendu, puis la demande se clôture au montant réel.
  await open(finance, title)
  await finance.getByTestId('request-return').click()
  await finance.getByTestId('request-return-confirm').click()
  await expect(finance.getByTestId('request-to-return')).toBeHidden()
  await finance.getByTestId('request-close').click()
  await expect(finance.getByTestId('request-track')).toHaveAttribute('data-done', '5')
  await expect(finance.getByTestId('request-amounts')).toContainText(/15\s000/)
  await finance.screenshot({ path: `test-results/demande-${info.project.name}.png` })
})
