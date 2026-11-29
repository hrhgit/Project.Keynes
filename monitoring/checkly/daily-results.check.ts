import { fileURLToPath } from 'node:url'
import { EmailAlertChannel, Frequency, MultiStepCheck } from 'checkly/constructs'
import { CHECK_NAME } from './monitor-settings.js'

const email = process.env.CHECKLY_ALERT_EMAIL?.trim()
if (!email) {
  throw new Error('CHECKLY_ALERT_EMAIL is required to configure the daily-results failure email channel.')
}

const alerts = new EmailAlertChannel('keynes-daily-results-email', {
  address: email,
  sendFailure: true,
  sendRecovery: true,
})

new MultiStepCheck('keynes-daily-results', {
  name: CHECK_NAME,
  runtimeId: '2026.04',
  frequency: Frequency.EVERY_10M,
  locations: ['us-east-1'],
  alertChannels: [alerts],
  code: { entrypoint: fileURLToPath(new URL('./daily-results.spec.ts', import.meta.url)) },
})
