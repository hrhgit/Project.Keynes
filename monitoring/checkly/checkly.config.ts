import { defineConfig } from 'checkly'

export default defineConfig({
  projectName: 'Project.Keynes NONPRODUCTION daily results',
  logicalId: 'keynes-nonproduction-daily-results',
  checks: { checkMatch: 'daily-results.check.ts' },
})
