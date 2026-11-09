import { expect, test } from '@playwright/test'

// Socle de sécurité HTTP (ticket #10) : en-têtes réellement servis par Caddy, CSP sans violation.

test('la page web porte les en-têtes de sécurité et aucune violation de la CSP', async ({
  page,
}) => {
  const violations: string[] = []
  page.on('console', (message) => {
    if (message.text().includes('Content Security Policy')) violations.push(message.text())
  })
  page.on('pageerror', (erreur) => violations.push(erreur.message))

  const reponse = await page.goto('/')
  await expect(page.getByTestId('etat-api')).toHaveText('Opérationnelle')

  const entetes = reponse?.headers() ?? {}
  expect(entetes['content-security-policy']).toBe(
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; " +
      "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; " +
      "form-action 'self'; frame-ancestors 'none'",
  )
  expect(entetes['strict-transport-security']).toBe('max-age=63072000; includeSubDomains')
  expect(entetes['x-content-type-options']).toBe('nosniff')
  expect(entetes['x-frame-options']).toBe('DENY')
  expect(entetes['referrer-policy']).toBe('no-referrer')
  expect(entetes['permissions-policy']).toBe(
    'camera=(), microphone=(), geolocation=(), payment=(), usb=()',
  )
  expect(entetes['cross-origin-opener-policy']).toBe('same-origin')
  expect(entetes['cross-origin-embedder-policy']).toBe('require-corp')
  expect(entetes['server']).toBeUndefined()
  expect(violations).toEqual([])
})

test("l'API garde sa propre politique, plus stricte, derrière le proxy", async ({ request }) => {
  const reponse = await request.get('/api/health')

  const entetes = reponse.headers()
  expect(entetes['content-security-policy']).toBe("default-src 'none'; frame-ancestors 'none'")
  expect(entetes['cache-control']).toBe('no-store')
  expect(entetes['x-request-id']).toMatch(/^[0-9a-f]{32}$/)
  expect(entetes['server']).toBeUndefined()
})

test('une requête modifiante venue d’un autre site est refusée par l’API', async ({ request }) => {
  const reponse = await request.post('/api/health', {
    headers: { Origin: 'https://site-pirate.example' },
  })

  expect(reponse.status()).toBe(403)
})

test("/api sans barre finale est servi par l'API, pas par l'interface web", async ({ request }) => {
  const reponse = await request.get('/api')

  expect(reponse.status()).toBe(404)
  expect(reponse.headers()['content-type']).toContain('application/json')
  expect(reponse.headers()['content-security-policy']).toBe(
    "default-src 'none'; frame-ancestors 'none'",
  )
})
