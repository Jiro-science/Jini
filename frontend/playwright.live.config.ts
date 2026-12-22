import base from './playwright.config.ts'
import { defineConfig } from '@playwright/test'

// Parcours à deux vraies personnes : exige la pile lancée ET le jeu de démonstration (demo-seed),
// dont les comptes n'existent pas encore quand la suite ordinaire tourne en CI.
export default defineConfig(base, {
  testDir: './e2e/live',
  testIgnore: [],
  use: { ...base.use, actionTimeout: 45_000 },
})
