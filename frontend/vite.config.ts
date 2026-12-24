import { readFileSync } from 'node:fs'

import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

/** La CSP du vrai site, lue chez Caddy : la version construite se vérifie avec la même règle. */
function policy(): string {
  const proxy = readFileSync(new URL('../proxy/Caddyfile', import.meta.url), 'utf8')
  const found = /\?Content-Security-Policy "([^"]+)"/.exec(proxy)?.[1]
  if (!found) throw new Error('CSP introuvable dans proxy/Caddyfile')
  return found
}

// En développement, /api est relayé vers l'API locale : même origine, comme derrière Caddy.
export default defineConfig(({ isPreview }) => ({
  plugins: [react()],
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8000',
    },
  },
  preview: isPreview ? { headers: { 'Content-Security-Policy': policy() } } : {},
}))
