// Code TOTP (RFC 6238 : HMAC-SHA1, 6 chiffres, 30 secondes) pour le compte de démonstration.
// Code de test uniquement : il joue le rôle de l'application d'authentification du téléphone.
import { createHmac } from 'node:crypto'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const BASE32 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'
const PERIODE_MS = 30_000

function decoderBase32(texte: string): Buffer {
  let bits = ''
  for (const caractere of texte.replace(/=+$/, '').toUpperCase()) {
    const valeur = BASE32.indexOf(caractere)
    if (valeur < 0) throw new Error('Secret TOTP invalide')
    bits += valeur.toString(2).padStart(5, '0')
  }
  const octets = []
  for (let i = 0; i + 8 <= bits.length; i += 8) octets.push(parseInt(bits.slice(i, i + 8), 2))
  return Buffer.from(octets)
}

export function codeTotp(secret: string, instant = Date.now()): string {
  const compteur = Buffer.alloc(8)
  compteur.writeBigUInt64BE(BigInt(Math.floor(instant / PERIODE_MS)))
  const empreinte = createHmac('sha1', decoderBase32(secret)).update(compteur).digest()
  const decalage = (empreinte.at(-1) ?? 0) & 0x0f
  const nombre = (empreinte.readUInt32BE(decalage) & 0x7fffffff) % 1_000_000
  return nombre.toString().padStart(6, '0')
}

// Le secret du compte de démonstration survit entre deux lancements des tests (pile locale
// conservée) ; jamais versionné (.gitignore). Un code n'est jamais réutilisé : Zitadel refuse le
// rejeu, on attend donc la période suivante si besoin.
const ETAT = join(dirname(fileURLToPath(import.meta.url)), '.etat', 'totp-demo.json')

type Etat = { secret: string; dernierePeriode?: number }

export function lireSecret(): string | undefined {
  try {
    return (JSON.parse(readFileSync(ETAT, 'utf-8')) as Etat).secret
  } catch {
    return undefined
  }
}

export function enregistrerSecret(secret: string): void {
  mkdirSync(dirname(ETAT), { recursive: true })
  writeFileSync(ETAT, JSON.stringify({ secret } satisfies Etat))
}

export async function codeFrais(secret: string): Promise<string> {
  let etat: Etat = { secret }
  try {
    etat = JSON.parse(readFileSync(ETAT, 'utf-8')) as Etat
  } catch {
    // Pas encore d'état : premier code.
  }
  let periode = Math.floor(Date.now() / PERIODE_MS)
  if (etat.dernierePeriode !== undefined && periode <= etat.dernierePeriode) {
    await new Promise((fin) =>
      setTimeout(fin, (etat.dernierePeriode! + 1) * PERIODE_MS - Date.now() + 200),
    )
    periode = Math.floor(Date.now() / PERIODE_MS)
  }
  mkdirSync(dirname(ETAT), { recursive: true })
  writeFileSync(ETAT, JSON.stringify({ secret, dernierePeriode: periode } satisfies Etat))
  return codeTotp(secret, periode * PERIODE_MS)
}
