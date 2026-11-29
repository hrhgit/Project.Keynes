# Project.Keynes NONPRODUCTION daily results

The GitHub Pages workflow builds and runs the fixed-seed golden replay twice on pushes to the fork's `master`, daily at 06:23 UTC, and on manual dispatch from `master`. The repository owner first selects **GitHub Actions** under **Settings → Pages → Source**. Checkly reads the published JSON every 10 minutes from `us-east-1`.

## Test and deploy with Checkly

From `monitoring/checkly`, use Node.js 22.13 or newer and run `npm ci`. With the published page available, supply your Checkly credentials and set `CHECKLY_ALERT_EMAIL` to the alert recipient in your shell or CI environment. Both commands load the email channel and fail project configuration if the address is empty.

```sh
npx checkly test --no-record
npx checkly deploy
```

The email channel sends failure and recovery alerts. The MultiStep Check uses Checkly runtime `2026.04`, which includes the pinned Playwright version. [Checkly MultiStep Check documentation](https://www.checklyhq.com/docs/constructs/multistep-check/)

## Run the same spec locally

Build the debug native extension first. From the repository root, using Godot 4.6.3, generate and serve the output over loopback. Use a fresh `work` directory for each run.

```sh
work=.codex-tmp/daily-results-local
python3 tools/ci/publish_daily_results.py --import --site "$work/site" --log-dir "$work/logs"
git log -1 --format='{"sha":"%H"}' > "$work/master.json"
python3 -m http.server 8765 --bind 127.0.0.1 --directory "$work"
```

In a second terminal from `monitoring/checkly`, run the request-only test. It needs no browser download or Checkly credentials.

```sh
npm ci
DAILY_RESULTS_URL=http://127.0.0.1:8765/site/daily-results.json \
DAILY_RESULTS_MASTER_URL=http://127.0.0.1:8765/master.json \
npx playwright test
```

The local master fixture represents the tested checkout. Omit `DAILY_RESULTS_MASTER_URL` to compare with GitHub's live `master`. These overrides are read only by the local Playwright config.

## What to investigate first

| Failure | First place to look |
| --- | --- |
| Pages status is outside HTTP 200, or the response is invalid JSON | Check Pages availability, the configured publishing source, and the most recent deployment. |
| The label, schema, seed, run count, days, or domain inventory is wrong | Check the published file and the publisher's `daily-results-logs` artifact for incomplete evidence or a schema change. |
| The replays differ or `identical` is false | Check the golden run logs and `golden/summary.json` for the first differing day and field. A failed run blocks publication, so this can surface as an old commit or timestamp. |
| A hash is malformed or `days_sha256` differs | Compare the published day rows with the generated artifact. The checksum covers the compact JSON of the day rows with alphabetically sorted object keys. |
| The full published commit differs from `master` outside the 90-minute grace period | Check the Pages workflow for a failed or slow build or deployment. For GitHub API failures, check the reported HTTP status, including rate limiting. |
| `generated_at` is invalid, in the future, or at least 36 hours old | Check whether GitHub Actions ran and deployed the latest scheduled replay. Check the timestamp in that run's artifact. |
