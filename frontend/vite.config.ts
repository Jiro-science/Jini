import { readFileSync } from 'node:fs'

import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

/** La CSP du vrai site, lue chez Caddy : la version construite se vérifie avec la même règle. */
function policy(): string {
  const proxy = readFileSync(new URL('../proxy/Caddyfile', import.meta.url), 'utf8')
  const found = /\?Content-Security-Policy "([^"]+)"/.exec(proxy)?.[1]
  if (!found) throw new Error('CSP introuvable dans proxy/Caddyfile')
  return found
}

/** L'application est demandée dès la lecture de la page, sans attendre que `main.tsx` la réclame. */
const early: Plugin = {
  name: 'jini-early',
  transformIndexHtml: {
    order: 'post',
    handler(_html, { bundle }) {
      const chunks = Object.values(bundle ?? {}).filter((c) => c.type === 'chunk')
      const start = chunks.find((c) => c.name === 'start')
      // Le reste est déjà demandé par Vite : ce que `main.tsx` importe.
      const main = chunks.find((c) => c.isEntry)
      const asked = new Set([main?.fileName, ...(main?.imports ?? [])])
      const wanted = start ? [start.fileName, ...start.imports].filter((f) => !asked.has(f)) : []
      return wanted.map((file) => ({
        tag: 'link',
        attrs: { rel: 'modulepreload', crossorigin: true, href: `/${file}` },
        injectTo: 'head' as const,
      }))
    },
  },
}

// En développement, /api est relayé vers l'API locale : même origine, comme derrière Caddy.
export default defineConfig(({ isPreview }) => ({
  plugins: [react(), early],
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            // Change rarement : reste en cache d'une version de Jini à l'autre.
            {
              name: 'react',
              test: /node_modules[\\/](react|react-dom|scheduler)[\\/]/,
              priority: 2,
            },
            // Ce que plusieurs pages partagent : un fichier, pas vingt.
            { name: 'shared', test: /[\\/]src[\\/]/, minShareCount: 4, priority: 1 },
          ],
        },
      },
    },
  },
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8000',
    },
  },
  preview: isPreview ? { headers: { 'Content-Security-Policy': policy() } } : {},
}))
