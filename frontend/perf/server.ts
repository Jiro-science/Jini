// Jini construit, servi comme derrière Caddy (compression, cache, CSP), avec une API fictive et un
// délai de réseau fixe : la mesure ne dépend ni de la base, ni de la machine, ni d'un compte.
import { existsSync, readFileSync } from 'node:fs'
import { createServer, type Server } from 'node:http'
import { extname, join, normalize } from 'node:path'
import { gzipSync } from 'node:zlib'

import { answers } from './data.ts'

const TYPES: Record<string, string> = {
  '.css': 'text/css',
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript',
  '.mjs': 'text/javascript',
  '.json': 'application/json',
  '.png': 'image/png',
  '.svg': 'image/svg+xml',
  '.webp': 'image/webp',
  '.woff2': 'font/woff2',
  '.webmanifest': 'application/manifest+json',
}
/** Réponse habituelle de l'API en local (p95 mesuré), sans le réseau, simulé par Lighthouse. */
const API_DELAY = 40

function policy(): string {
  const proxy = readFileSync(new URL('../../proxy/Caddyfile', import.meta.url), 'utf8')
  return /\?Content-Security-Policy "([^"]+)"/.exec(proxy)?.[1] ?? ''
}

export function serve(folder: string, port: number): Promise<Server> {
  const headers = { 'Content-Security-Policy': policy(), 'X-Content-Type-Options': 'nosniff' }
  const server = createServer((request, response) => {
    const { pathname } = new URL(request.url ?? '/', 'http://perf')
    const reply = (status: number, type: string, body: Buffer, cache: string) => {
      const small = !/^(font|image)\//.test(type) && body.length > 512
      response.writeHead(status, {
        ...headers,
        'Content-Type': type,
        'Cache-Control': cache,
        ...(small ? { 'Content-Encoding': 'gzip', Vary: 'Accept-Encoding' } : {}),
      })
      response.end(small ? gzipSync(body) : body)
    }
    // Sans direct : une connexion ouverte ferait attendre Lighthouse jusqu'à sa limite.
    if (pathname === '/api/messaging/stream') {
      response.writeHead(204, headers)
      response.end()
      return
    }
    if (pathname.startsWith('/api/')) {
      const found = answers(pathname)
      setTimeout(
        () =>
          reply(
            found === undefined ? 404 : 200,
            'application/json',
            Buffer.from(JSON.stringify(found ?? {})),
            'no-store',
          ),
        API_DELAY,
      )
      return
    }
    const asked = join(folder, normalize(pathname))
    const file = extname(asked) && existsSync(asked) ? asked : join(folder, 'index.html')
    const cache = pathname.startsWith('/assets/')
      ? 'public, max-age=31536000, immutable'
      : 'no-cache'
    reply(200, TYPES[extname(file)] ?? 'application/octet-stream', readFileSync(file), cache)
  })
  return new Promise((resolve) => server.listen(port, '127.0.0.1', () => resolve(server)))
}
