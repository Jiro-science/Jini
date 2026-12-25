// Budget de performance (#247) : `npm run perf` après `npm run build`. Lighthouse au format
// téléphone (processeur quatre fois plus lent, « Fast 4G ») et taille du JavaScript par page.
// Lighthouse est appelé par npm, à une version fixe : ni dépendance de Jini, ni code livré.
//
//   npm run perf -- [dossier construit] [--report dossier] [--look]
//
// `--look` montre les mesures sans jamais échouer (pour comparer une ancienne version).
import { spawn } from 'node:child_process'
import { mkdirSync, mkdtempSync, readFileSync, rmSync } from 'node:fs'
import type { AddressInfo } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

import { chromium } from '@playwright/test'

import { serve } from './server.ts'

const LIGHTHOUSE = 'lighthouse@13.9.0'
const npm = process.env.npm_execpath ?? ''
if (!npm.endsWith('.js')) throw new Error('À lancer par « npm run perf ».')
const PAGES = [
  ['accueil', '/'],
  ['messagerie', '/messagerie'],
  ['depenses', '/expenses'],
  ['capital', '/capital'],
] as const

const LEAST = { performance: 95, accessibility: 95, 'best-practices': 95 }
const MOST = { lcp: 2000, cls: 0.05, tbt: 200 }
/** Ko de JavaScript compressé qu'il faut pour afficher une page, sans celles que Jini prépare ensuite,
 * au repos : leur moment dépend de la vitesse de la machine. */
const SCRIPTS = 170

const args = process.argv.slice(2)
/** « Fast 4G » des outils de Chrome ; `--slow` : le réseau par défaut de Lighthouse. */
const NETWORK = args.includes('--slow') ? { rtt: 150, kbps: 1638 } : { rtt: 60, kbps: 9000 }
const look = args.includes('--look')
const at = args.indexOf('--report')
const report = at >= 0 ? args[at + 1] : undefined
const folder = args.find((a, i) => !a.startsWith('--') && (at < 0 || i !== at + 1)) ?? 'dist'

type Audit = { numericValue?: number }
// Le type du navigateur n'existe pas ici quand l'image se construit sans les tests.
type Script = { name: string; encodedBodySize: number }
type Result = {
  categories: Record<string, { score: number | null }>
  audits: Record<string, Audit>
}

function lighthouse(url: string, output: string): Promise<Result> {
  return new Promise((resolve, reject) => {
    const command = [
      npm,
      'exec',
      '--yes',
      LIGHTHOUSE,
      '--',
      url,
      '--quiet',
      '--output=json,html',
      `--output-path=${output}`,
      '--only-categories=performance,accessibility,best-practices',
      '--throttling.cpuSlowdownMultiplier=4',
      `--throttling.rttMs=${NETWORK.rtt}`,
      `--throttling.throughputKbps=${NETWORK.kbps}`,
      // Sans bac à sable, comme Playwright : la CI l'interdit, et la page est la nôtre, en local.
      '--chrome-flags=--headless=new --no-sandbox',
    ]
    // Node lance npm lui-même : aucun interpréteur de commandes, même sous Windows.
    const child = spawn(process.execPath, command, {
      stdio: ['ignore', 'ignore', 'pipe'],
      // Aucun programme d'installation de paquet ne s'exécute.
      env: {
        ...process.env,
        npm_config_ignore_scripts: 'true',
        CHROME_PATH: process.env.CHROME_PATH ?? chromium.executablePath(),
      },
    })
    let said = ''
    child.stderr.on('data', (part: Buffer) => (said += part.toString()))
    child.on('close', () => {
      try {
        // Sous Windows, Chrome garde parfois son dossier ouvert : le rapport, lui, est écrit.
        resolve(JSON.parse(readFileSync(`${output}.report.json`, 'utf8')) as Result)
      } catch {
        reject(new Error(`Lighthouse n'a rien rendu : ${said.slice(-800)}`))
      }
    })
  })
}

const temporary = mkdtempSync(join(tmpdir(), 'jini-perf-'))
if (report) mkdirSync(report, { recursive: true })
const server = await serve(folder, 0)
const { port } = server.address() as AddressInfo
const failures: string[] = []
const browser = await chromium.launch()
const rows: Record<string, string | number>[] = []

/** Ouvre la page comme une personne qui économise ses données : rien ne se prépare d'avance. */
async function scriptsOf(url: string): Promise<number> {
  const page = await browser.newPage()
  await page.addInitScript(() =>
    Object.defineProperty(navigator, 'connection', { value: { saveData: true } }),
  )
  await page.goto(url)
  await page.locator('main:not(:has(.page-skeleton))').first().waitFor()
  await page.waitForTimeout(2500)
  const bytes = await page.evaluate(() =>
    (performance.getEntriesByType('resource') as unknown as Script[])
      .filter((r) => new URL(r.name).pathname.endsWith('.js'))
      .reduce((sum, r) => sum + r.encodedBodySize, 0),
  )
  await page.close()
  return Math.round(bytes / 1024)
}

async function measure(name: string, path: string) {
  const failed: string[] = []
  const { categories, audits } = await lighthouse(
    `http://127.0.0.1:${port}${path}`,
    join(report ?? temporary, name),
  )
  const score = (key: string) => Math.round((categories[key]?.score ?? 0) * 100)
  const value = (key: string) => audits[key]?.numericValue ?? 0
  const measured = {
    lcp: Math.round(value('largest-contentful-paint')),
    cls: Number(value('cumulative-layout-shift').toFixed(3)),
    tbt: Math.round(value('total-blocking-time')),
  }
  const js = await scriptsOf(`http://127.0.0.1:${port}${path}`)
  const row = {
    page: name,
    performance: score('performance'),
    accessibilité: score('accessibility'),
    pratiques: score('best-practices'),
    'FCP ms': Math.round(value('first-contentful-paint')),
    'LCP ms': measured.lcp,
    'TBT ms': measured.tbt,
    CLS: measured.cls,
    'JS Ko': js,
  }
  for (const [key, least] of Object.entries(LEAST))
    if (score(key) < least) failed.push(`${name} : ${key} ${score(key)}, au moins ${least}`)
  for (const [key, most] of Object.entries(MOST))
    if (measured[key as keyof typeof MOST] > most)
      failed.push(`${name} : ${key} ${measured[key as keyof typeof MOST]}, au plus ${most}`)
  if (js > SCRIPTS) failed.push(`${name} : ${js} Ko de JavaScript, au plus ${SCRIPTS}`)
  return { row, failed }
}

for (const [name, path] of PAGES) {
  let { row, failed } = await measure(name, path)
  // Une machine partagée ralentit parfois : seul un dépassement qui se répète compte.
  if (failed.length > 0 && !look) ({ row, failed } = await measure(name, path))
  rows.push(row)
  failures.push(...failed)
}

await browser.close()
server.closeAllConnections()
server.close()
try {
  rmSync(temporary, { recursive: true, force: true })
} catch {
  // Dossier temporaire encore ouvert par Chrome : le système le nettoiera.
}
console.table(rows)
if (failures.length > 0) console.log(`Budget dépassé :\n- ${failures.join('\n- ')}`)
process.exit(failures.length > 0 && !look ? 1 : 0)
