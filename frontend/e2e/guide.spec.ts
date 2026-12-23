// Mode d'emploi (SPEC §4.9, #23), API simulée : la notice puis la visite à la première connexion,
// « J'ai lu » enregistré ; le guide ne montre que les sections reçues ; l'aide « ? » d'une page
// ouvre sa section. Le filtrage par permission est vérifié par test_guide.py.
import { expect, test, type Page, type Route } from '@playwright/test'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const GUIDE = {
  themes: [
    { id: 'start', title: 'Pour commencer' },
    { id: 'company', title: "La vie de l'entreprise" },
  ],
  sections: [
    {
      id: 'a-faire',
      title: 'Savoir ce que je dois faire',
      path: '/',
      theme: 'start',
      summary: 'Ce qui vous attend.',
      body: ["Ouvrez l'accueil.", 'Répondez.'],
      tips: [],
    },
    {
      id: 'objectifs',
      title: 'Suivre les objectifs',
      path: '/objectifs',
      theme: 'company',
      summary: "Où va l'entreprise.",
      body: ['Ouvrez « Objectifs ».'],
      tips: ['Abandonner demande un motif.'],
    },
  ],
  tour: [
    { id: 'a-faire', title: 'À faire', path: '/', text: 'Commencez ici.' },
    { id: 'objectifs', title: 'Objectifs', path: '/objectifs', text: 'Les objectifs.' },
  ],
  notice: {
    version: '2026-11-18',
    provisional: true,
    summary: [{ title: 'Qui traite vos données', text: 'En bref.' }],
    parts: [{ title: 'Qui traite vos données', text: 'Texte complet.' }],
    acknowledged: false,
  },
}

async function mock(page: Page, acknowledged: boolean) {
  const posts: string[] = []
  await page.route('**/api/auth/session', (route) =>
    json(route, 200, { csrf_token: 'csrf', expires_at: '2026-11-18T17:00:00Z' }),
  )
  await page.route('**/api/guide**', (route) => {
    if (route.request().method() === 'POST') {
      posts.push(route.request().url())
      return json(route, 200, { version: '2026-11-18' })
    }
    return json(route, 200, { ...GUIDE, notice: { ...GUIDE.notice, acknowledged } })
  })
  return posts
}

test('the notice then the tour are shown once, then acknowledged', async ({ page }) => {
  const posts = await mock(page, false)
  await page.goto('/guide')
  const welcome = page.getByTestId('welcome')
  // L'essentiel d'abord ; le texte complet se déplie.
  await expect(welcome.getByTestId('notice')).toContainText('En bref.')
  const full = welcome.getByText('Texte complet.')
  await expect(full).toBeHidden()
  await welcome.getByTestId('notice-full').locator('summary').click()
  await expect(full).toBeVisible()
  await page.getByTestId('welcome-next').click()
  await expect(page.getByTestId('tour-step')).toHaveText('Commencez ici.')
  await page.getByTestId('welcome-next').click()
  await expect(page.getByTestId('tour-step')).toHaveText('Les objectifs.')
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow).toBeLessThanOrEqual(0)
  if (process.env.JINI_SCREENSHOTS)
    await page.screenshot({
      path: `${process.env.JINI_SCREENSHOTS}/welcome-${test.info().project.name}.png`,
    })
  await page.getByTestId('welcome-done').click()
  await expect(welcome).toHaveCount(0)
  expect(posts).toHaveLength(1)
  expect(posts[0]).toContain('/api/guide/notice')
})

test('the guide shows only the sections it receives', async ({ page }) => {
  await mock(page, true)
  await page.goto('/guide#objectifs')
  await expect(page.getByTestId('welcome')).toHaveCount(0)
  await expect(page.getByTestId('guide-section')).toHaveCount(2)
  await expect(page.locator('#objectifs')).toBeInViewport()
  await expect(page.getByTestId('guide-answer')).toContainText('Ouvrez « Objectifs ».')
})

test('one answer is open at a time, and the search keeps only what matches', async ({ page }) => {
  await mock(page, true)
  await page.goto('/guide')
  await expect(page.getByTestId('guide-answer')).toHaveCount(0)
  await page.getByRole('button', { name: 'Savoir ce que je dois faire' }).click()
  await expect(page.getByTestId('guide-answer')).toContainText("Ouvrez l'accueil.")
  await page.getByRole('button', { name: 'Suivre les objectifs' }).click()
  await expect(page.getByTestId('guide-answer')).toHaveCount(1)
  await page.getByTestId('guide-search').fill('accueil')
  await expect(page.getByTestId('guide-section')).toHaveCount(1)
  await page.getByTestId('guide-search').fill('zzz')
  await expect(page.getByTestId('guide-none')).toBeVisible()
})

test('the help mark of a page opens its section', async ({ page }) => {
  await mock(page, true)
  await page.route('**/api/objectives**', (route) =>
    json(route, 200, { objectives: [], can_create: false, departments: [], people: [] }),
  )
  await page.goto('/objectifs')
  await expect(page.getByTestId('help')).toHaveAttribute('href', '/guide#objectifs')
  await page.getByTestId('help').click()
  await expect(page).toHaveURL('/guide#objectifs')
})
