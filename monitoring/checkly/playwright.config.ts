import { defineConfig } from '@playwright/test'
import type { MonitorOptions } from './daily-results.spec.js'
import { DAILY_RESULTS_URL, MASTER_COMMIT_URL } from './monitor-settings.js'

export default defineConfig<MonitorOptions>({
  testMatch: 'daily-results.spec.ts',
  use: {
    dailyResultsUrl: process.env.DAILY_RESULTS_URL ?? DAILY_RESULTS_URL,
    masterCommitUrl: process.env.DAILY_RESULTS_MASTER_URL ?? MASTER_COMMIT_URL,
  },
})
