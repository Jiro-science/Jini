import { expect, test } from '@playwright/test'

import { OTHER, OVERVIEW, signIn, TEAM } from './messaging.ts'

// Fil d'activité (SPEC §6.L), API simulée : seule la liste défile, jamais la page.

const ITEMS = Array.from({ length: 30 }, (_, index) => ({
  kind: 'added',
  at: new Date(Date.UTC(2026, 11, 1, 8, index)).toISOString(),
  by: OTHER,
  conversation_id: TEAM,
  message_id: null,
  thread_id: null,
  excerpt: null,
  reaction: null,
  team_id: TEAM,
  shared_history: false,
  unread: true,
}))

test('a long activity list scrolls by itself, not the page', async ({ page }) => {
  await signIn(page, { ...OVERVIEW, activity: 30 })
  await page.route('**/api/messaging/activity**', (route) =>
    route.fulfill({ json: { items: ITEMS } }),
  )
  await page.goto('/messagerie')
  await page.getByTestId('section-activity').click()
  await expect(page.getByTestId('activity').first()).toBeVisible()
  const heights = await page.evaluate(() => {
    const list = document.querySelector('[data-testid=activity-list]')!
    const root = document.documentElement
    return {
      page: root.scrollHeight - root.clientHeight,
      list: list.scrollHeight - list.clientHeight,
    }
  })
  expect(heights.list).toBeGreaterThan(0)
  // Un pixel d'arrondi : la hauteur de l'écran simulé n'est pas entière.
  expect(heights.page).toBeLessThanOrEqual(1)
})
