// Mode d'emploi (SPEC §4.9, #23), API simulée : la notice puis la visite à la première connexion,
// « J'ai lu » enregistré ; le guide ne montre que les sections reçues ; l'aide « ? » d'une page
// ouvre sa section. Le filtrage par permission est vérifié par test_guide.py.
import { expect, test, type Page, type Route } from '@playwright/test'

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const GUIDE = {
  sections: [
    { id: 'a-faire', title: 'À faire pour moi', path: '/', body: ['Ce qui vous attend.'] },
    { id: 'objectifs', title: 'Objectifs', path: '/objectifs', body: ['Les objectifs.'] },
  ],
  tour: [
    { id: 'a-faire', title: 'À faire pour moi', path: '/', text: 'Commencez ici.' },
    { id: 'objectifs', title: 'Objectifs', path: '/objectifs', text: 'Les objectifs.' },
  ],
  notice: {
    version: '2026-11-18',
    provisional: true,
    parts: [{ title: 'Qui traite vos données', text: 'TaxiPay SAS.' }],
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
  await expect(welcome.getByTestId('notice')).toBeVisible()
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
