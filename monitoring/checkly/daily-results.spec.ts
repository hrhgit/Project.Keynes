import { createHash } from 'node:crypto'
import { expect, test as base, type APIRequestContext } from '@playwright/test'
import {
  CHECK_NAME, DAILY_RESULTS_URL, DAYS, DOMAINS, MASTER_COMMIT_URL,
  MASTER_GRACE_MINUTES, MAX_RESULT_AGE_HOURS, MIN_RUNS, SCHEMA, SEED,
} from './monitor-settings.js'

export type MonitorOptions = { dailyResultsUrl: string, masterCommitUrl: string }

const test = base.extend<MonitorOptions>({
  dailyResultsUrl: [DAILY_RESULTS_URL, { option: true }],
  masterCommitUrl: [MASTER_COMMIT_URL, { option: true }],
})

const SHA = /^[0-9a-f]{40}$/
const UTC_TIMESTAMP = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|\+00:00)$/

function object(value: unknown, field: string): Record<string, unknown> {
  expect(value !== null && typeof value === 'object' && !Array.isArray(value),
    `${field} must be a JSON object. Received ${JSON.stringify(value)}.`).toBe(true)
  return value as Record<string, unknown>
}

function digitHash(value: unknown, field: string): string {
  expect(value, `${field} must be a digit-string hash. Received ${JSON.stringify(value)}.`)
    .toEqual(expect.stringMatching(/^[0-9]+$/))
  return value as string
}

function timestamp(value: unknown, field: string): number {
  expect(value, `${field} must be an ISO 8601 UTC timestamp. Received ${JSON.stringify(value)}.`)
    .toEqual(expect.stringMatching(UTC_TIMESTAMP))
  const milliseconds = Date.parse(value as string)
  expect(Number.isFinite(milliseconds) &&
    new Date(milliseconds).toISOString().slice(0, 19) === (value as string).slice(0, 19),
  `${field} must be a valid timestamp. Received ${value}.`).toBe(true)
  return milliseconds
}

async function getJson(request: APIRequestContext, url: string, source: string) {
  const response = await request.get(url, {
    headers: { Accept: 'application/json', 'Cache-Control': 'no-cache' },
  })
  expect(response.status(), `${source} GET ${url} must return HTTP 200. Received HTTP ${response.status()}.`)
    .toBe(200)
  const contentType = response.headers()['content-type']
  expect(contentType, `${source} GET ${url} must return JSON. Received Content-Type ${contentType}.`)
    .toEqual(expect.stringMatching(/^application\/(?:[\w.+-]+\+)?json(?:\s*;|$)/i))
  try {
    return object(await response.json(), source)
  } catch (error) {
    if (error instanceof SyntaxError) {
      throw new Error(`${source} GET ${url} returned invalid JSON. ${error.message}`)
    }
    throw error
  }
}

test(CHECK_NAME, async ({ request, dailyResultsUrl, masterCommitUrl }) => {
  const page = await test.step('Fetch daily results JSON', () => getJson(request, dailyResultsUrl, 'Pages'))

  await test.step('Verify the complete deterministic replay', () => {
    expect(page.label, `label must start with NONPRODUCTION. Received ${JSON.stringify(page.label)}.`)
      .toEqual(expect.stringMatching(/^NONPRODUCTION/))
    expect(page.schema, `schema must be ${SCHEMA}. Received ${JSON.stringify(page.schema)}.`).toBe(SCHEMA)
    expect(page.seed, `seed must be ${SEED}. Received ${JSON.stringify(page.seed)}.`).toBe(SEED)
    expect(page.days_requested, `days_requested must be ${DAYS.length}. Received ${JSON.stringify(page.days_requested)}.`)
      .toBe(DAYS.length)
    expect(page.identical, `Golden replay identical must be true. Received identical=${JSON.stringify(page.identical)}.`)
      .toBe(true)
    expect(Number.isInteger(page.runs) && Number(page.runs) >= MIN_RUNS,
      `runs must be an integer >= ${MIN_RUNS}. Received ${JSON.stringify(page.runs)}.`).toBe(true)

    expect(Array.isArray(page.days), `days must be an array. Received ${JSON.stringify(page.days)}.`).toBe(true)
    const rows = (page.days as unknown[]).map((row, index) => object(row, `days[${index}]`))
    const dayNumbers = rows.map(row => row.day)
    expect(dayNumbers, `Expected days ${DAYS.join(', ')} in order. Received ${JSON.stringify(dayNumbers)}.`)
      .toEqual(DAYS)

    const days = rows.map(row => {
      const domains = object(row.domain_hashes, `day ${row.day} domain_hashes`)
      const keys = Object.keys(domains).sort()
      expect(keys, `Day ${row.day} requires domains ${DOMAINS.join(', ')}. Received ${keys.join(', ')}.`)
        .toEqual(DOMAINS)
      return {
        day: row.day,
        domain_hashes: Object.fromEntries(DOMAINS.map(domain => [domain, digitHash(domains[domain], `Day ${row.day} ${domain}`)])),
        whole_economy_hash: digitHash(row.whole_economy_hash, `Day ${row.day} whole_economy_hash`),
      }
    })
    const checksum = createHash('sha256').update(JSON.stringify(days)).digest('hex')
    expect(checksum,
      `Daily hash checksum mismatch. Published days_sha256=${JSON.stringify(page.days_sha256)}, computed=${checksum}.`)
      .toBe(page.days_sha256)
  })

  await test.step('Verify results were generated recently', () => {
    const generatedAt = timestamp(page.generated_at, 'generated_at')
    const ageHours = (Date.now() - generatedAt) / 3_600_000
    expect(ageHours >= 0 && ageHours < MAX_RESULT_AGE_HOURS,
      `generated_at=${page.generated_at} is ${ageHours.toFixed(2)} hours old. Expected age >= 0 and < ${MAX_RESULT_AGE_HOURS} hours.`)
      .toBe(true)
  })

  await test.step('Compare the published commit with master', async () => {
    expect(page.commit, `Pages commit must be a full SHA. Received ${JSON.stringify(page.commit)}.`)
      .toEqual(expect.stringMatching(SHA))
    const master = await getJson(request, masterCommitUrl, 'GitHub master')
    expect(master.sha, `Master SHA must be a full SHA. Received ${JSON.stringify(master.sha)}.`)
      .toEqual(expect.stringMatching(SHA))
    if (page.commit === master.sha) return

    const commit = object(master.commit, `master ${master.sha} commit`)
    const committer = object(commit.committer, `master ${master.sha} committer`)
    const committedAt = timestamp(committer.date, `master ${master.sha} committer date`)
    const ageMinutes = (Date.now() - committedAt) / 60_000
    expect(ageMinutes >= 0 && ageMinutes < MASTER_GRACE_MINUTES,
      `Pages commit ${page.commit} differs from master ${master.sha}. Master committed at ${committer.date} (${ageMinutes.toFixed(2)} minutes ago). Expected age >= 0 and < ${MASTER_GRACE_MINUTES} minutes for a mismatch.`)
      .toBe(true)
  })
})
