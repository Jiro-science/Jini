import { defineConfig, devices } from '@playwright/test'

// Les tests visent la pile complète (Caddy + API) lancée par Docker Compose.
// JINI_BASE_URL permet de viser une autre adresse (par exemple le serveur de développement Vite).
const WRITING = '**/messaging-{composer,preferences,bubbles}.spec.ts'

export default defineConfig({
  testDir: './e2e',
  // Parcours sur le jeu de démonstration : playwright.live.config.ts.
  testIgnore: '**/live/**',
  forbidOnly: !!process.env.CI,
  // Un seul navigateur à la fois : les parcours partagent le compte de démonstration de Zitadel
  // (son second facteur, un code TOTP utilisable une seule fois).
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: process.env.JINI_BASE_URL ?? 'http://127.0.0.1:8080',
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'ordinateur', use: { ...devices['Desktop Chrome'] } },
    { name: 'telephone', use: { ...devices['Pixel 7'] } },
    // La zone d'écriture dépend du navigateur (Editor.tsx) : aussi sous WebKit (iPhone, Safari) et
    // Firefox.
    { name: 'iphone', testMatch: WRITING, use: { ...devices['iPhone 15'] } },
    { name: 'safari', testMatch: WRITING, use: { ...devices['Desktop Safari'] } },
    { name: 'firefox', testMatch: WRITING, use: { ...devices['Desktop Firefox'] } },
  ],
})
