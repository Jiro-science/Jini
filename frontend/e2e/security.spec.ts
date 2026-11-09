import { expect, test } from '@playwright/test'

// Socle de sécurité HTTP (ticket #10) : en-têtes réellement servis par Caddy, CSP sans violation.

test('web page carries security headers and no CSP violation', async ({ page }) => {
  const violations: string[] = []
  page.on('console', (message) => {
    if (message.text().includes('Content Security Policy')) violations.push(message.text())
  })
  page.on('pageerror', (error) => violations.push(error.message))

  const response = await page.goto('/')
  await expect(page.getByTestId('api-status')).toHaveAttribute('data-status', 'up')

  const headers = response?.headers() ?? {}
  expect(headers['content-security-policy']).toBe(
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; " +
      "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; " +
      "form-action 'self'; frame-ancestors 'none'",
  )
  expect(headers['strict-transport-security']).toBe('max-age=63072000; includeSubDomains')
  expect(headers['x-content-type-options']).toBe('nosniff')
  expect(headers['x-frame-options']).toBe('DENY')
  expect(headers['referrer-policy']).toBe('no-referrer')
  expect(headers['permissions-policy']).toBe(
    'camera=(), microphone=(), geolocation=(), payment=(), usb=()',
  )
  expect(headers['cross-origin-opener-policy']).toBe('same-origin')
  expect(headers['cross-origin-embedder-policy']).toBe('require-corp')
  expect(headers['server']).toBeUndefined()
  expect(violations).toEqual([])
})

test('API keeps its own stricter policy behind the proxy', async ({ request }) => {
  const response = await request.get('/api/health')

  const headers = response.headers()
  expect(headers['content-security-policy']).toBe("default-src 'none'; frame-ancestors 'none'")
  expect(headers['cache-control']).toBe('no-store')
  expect(headers['x-request-id']).toMatch(/^[0-9a-f]{32}$/)
  expect(headers['server']).toBeUndefined()
})

test('state-changing request from another site is refused by the API', async ({ request }) => {
  const response = await request.post('/api/health', {
    headers: { Origin: 'https://attacker.example' },
  })

  expect(response.status()).toBe(403)
})

test('/api without trailing slash is served by the API, not the web app', async ({ request }) => {
  const response = await request.get('/api')

  expect(response.status()).toBe(404)
  expect(response.headers()['content-type']).toContain('application/json')
  expect(response.headers()['content-security-policy']).toBe(
    "default-src 'none'; frame-ancestors 'none'",
  )
})
