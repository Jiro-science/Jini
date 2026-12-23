// Gestes communs aux formulaires de Jini (docs/agents/FORMULAIRES.md) : pastilles, date, mois et
// étapes au téléphone.
import { expect, type Locator, type Page } from '@playwright/test'

/** Choisit une pastille ou une carte par sa valeur stockée. */
export async function choose(form: Page | Locator, name: string, value: string) {
  await form.locator(`input[type=radio][name="${name}"][value="${value}"]`).check()
}

/** Une autre date qu'« Aujourd'hui » ou « Hier ». */
export async function chooseDay(form: Page | Locator, name: string, day: string) {
  await form.getByTestId(`${name}-day`).locator('input[value=other]').check()
  await form.locator(`input[name=${name}]`).fill(day)
}

/** Ouvre la grille du sélecteur de mois, va à la bonne année, puis choisit le mois. */
export async function chooseMonth(page: Page, testId: string, month: string) {
  await page.getByTestId(`${testId}-open`).click()
  const wanted = Number(month.slice(0, 4))
  const year = page.locator('.month-year strong').filter({ visible: true })
  const shown = Number(await year.innerText())
  const arrow = page.getByRole('button', {
    name: shown > wanted ? 'Année précédente' : 'Année suivante',
  })
  for (let i = 0; i < Math.abs(shown - wanted); i += 1) await arrow.click()
  await expect(year).toHaveText(String(wanted))
  await page.getByTestId(`${testId}-${month}`).click()
}

/** Au téléphone, passe à l'étape suivante ; sur grand écran, tout est déjà sur une page. */
export async function nextStep(page: Page) {
  if ((page.viewportSize()?.width ?? 1280) < 720) await page.getByTestId('step-next').click()
}
