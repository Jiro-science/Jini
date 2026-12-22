// Code TOTP (RFC 6238 : HMAC-SHA1, 6 chiffres, 30 secondes) pour le compte de test « e2e ».
// Code de test uniquement : il joue le rôle de l'application d'authentification du téléphone.
import { createHmac } from 'node:crypto'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const BASE32 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'
const PERIOD_MS = 30_000

function decodeBase32(input: string): Buffer {
  let bits = ''
  for (const char of input.replace(/=+$/, '').toUpperCase()) {
    const value = BASE32.indexOf(char)
    if (value < 0) throw new Error('Invalid TOTP secret')
    bits += value.toString(2).padStart(5, '0')
  }
  const bytes = []
  for (let i = 0; i + 8 <= bits.length; i += 8) bytes.push(parseInt(bits.slice(i, i + 8), 2))
  return Buffer.from(bytes)
}

export function totpCode(secret: string, instant = Date.now()): string {
  const counter = Buffer.alloc(8)
  counter.writeBigUInt64BE(BigInt(Math.floor(instant / PERIOD_MS)))
  const hash = createHmac('sha1', decodeBase32(secret)).update(counter).digest()
  const offset = (hash.at(-1) ?? 0) & 0x0f
  const number = (hash.readUInt32BE(offset) & 0x7fffffff) % 1_000_000
  return number.toString().padStart(6, '0')
}

// Le secret du compte « e2e » survit entre deux lancements des tests (pile locale
// conservée) ; jamais versionné (.gitignore). Un code n'est jamais réutilisé : Zitadel refuse le
// rejeu, on attend donc la période suivante si besoin.
const STATE = join(dirname(fileURLToPath(import.meta.url)), '.state')
const fileOf = (user: string) => join(STATE, `totp-${user}.json`)

type State = { secret: string; lastPeriod?: number }

export function readSecret(user = 'e2e'): string | undefined {
  try {
    return (JSON.parse(readFileSync(fileOf(user), 'utf-8')) as State).secret
  } catch {
    return undefined
  }
}

export function saveSecret(secret: string, user = 'e2e'): void {
  mkdirSync(STATE, { recursive: true })
  writeFileSync(fileOf(user), JSON.stringify({ secret } satisfies State))
}

export async function freshCode(secret: string, user = 'e2e'): Promise<string> {
  let state: State = { secret }
  try {
    state = JSON.parse(readFileSync(fileOf(user), 'utf-8')) as State
  } catch {
    // Pas encore d'état : premier code.
  }
  let period = Math.floor(Date.now() / PERIOD_MS)
  if (state.lastPeriod !== undefined && period <= state.lastPeriod) {
    const waitMs = (state.lastPeriod + 1) * PERIOD_MS - Date.now() + 200
    await new Promise((done) => setTimeout(done, waitMs))
    period = Math.floor(Date.now() / PERIOD_MS)
  }
  mkdirSync(STATE, { recursive: true })
  writeFileSync(fileOf(user), JSON.stringify({ secret, lastPeriod: period } satisfies State))
  return totpCode(secret, period * PERIOD_MS)
}
