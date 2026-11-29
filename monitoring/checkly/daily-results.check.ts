import { fileURLToPath } from 'node:url'
import { AlertEscalationBuilder, EmailAlertChannel, Frequency, MultiStepCheck, RetryStrategyBuilder } from 'checkly/constructs'
import { ALERT_AFTER_FAILED_RUNS, CHECK_NAME } from './monitor-settings.js'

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
  alertEscalationPolicy: AlertEscalationBuilder.runBasedEscalation(ALERT_AFTER_FAILED_RUNS),
  retryStrategy: RetryStrategyBuilder.noRetries(),
  code: { entrypoint: fileURLToPath(new URL('./daily-results.spec.ts', import.meta.url)) },
})
