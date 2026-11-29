# Project.Keynes NONPRODUCTION daily results

The GitHub Pages workflow builds and runs the fixed-seed golden replay twice on pushes to the fork's `master`, daily at 06:23 UTC, and on manual dispatch from `master`. A new run can cancel an in-progress build. The workflow verifies master before uploading the site and again after entering the serialized deployment job. A superseded artifact is skipped with both SHAs in the job log. An in-flight deployment finishes and the next eligible deployment follows. The repository owner first selects **GitHub Actions** under **Settings → Pages → Source**.

## Test and deploy with Checkly

From `monitoring/checkly`, use Node.js 22.13 or newer and run `npm ci`. With the published page available, supply your Checkly credentials and set `CHECKLY_ALERT_EMAIL` to the alert recipient in your shell or CI environment. Both commands load the email channel and fail project configuration if the address is empty.

```sh
npx checkly test --no-record
npx checkly deploy
```

The MultiStep Check uses runtime `2026.04` and runs every 10 minutes from `us-east-1`. It reads `refs/heads/master` over Git's public HTTPS ref advertisement. A mismatch or a failed lookup appears as a failed run immediately. Checkly sends a failure email after **five consecutive failed scheduled runs**, its maximum run-based threshold. A successful run resets the count. This measures how long the problem was observed, independent of the commit date and the age of the last good page. [Checkly MultiStep Check documentation](https://www.checklyhq.com/docs/constructs/multistep-check/) · [Checkly alert settings schema](https://api.checklyhq.com/openapi.json)

At the normal cadence, email follows about 40 minutes after the first failed check. A slower healthy build can still alert. A short failure can clear before email, and missed runs can extend the delay. The policy applies to every failure on this check, including bad replay data and GitHub unavailability. The Git endpoint avoids the unauthenticated REST quota, and it can still be throttled or unavailable. A stale ref advertisement could briefly hide a mismatch. The request asks intermediaries to avoid caching it. [Git HTTP protocol](https://git-scm.com/docs/gitprotocol-http)

## Run the same spec locally

From `monitoring/checkly`, run `npm ci` and `python3 test-monitor.py` to feed a Python-produced JSON fixture and Git responses to the deployed spec over loopback. This needs no browser download or Checkly credentials.

To include a real replay, build the debug native extension first. From the repository root, use Godot 4.6.3 and a fresh output directory.

```sh
work=.codex-tmp/daily-results-local
python3 tools/ci/publish_daily_results.py --import --site "$work/site" --log-dir "$work/logs"
python3 monitoring/checkly/test-monitor.py --real-json "$work/site/daily-results.json"
```

To run one request-only test against your own HTTP server, set `DAILY_RESULTS_URL`. In the following example, the second URL serves a Git v0 ref advertisement with content type `application/x-git-upload-pack-advertisement` and an exact `refs/heads/master` record. Omit that second override to use the public Git URL. The overrides are read only by the local Playwright config.

```sh
DAILY_RESULTS_URL=http://127.0.0.1:8765/daily-results.json \
DAILY_RESULTS_MASTER_URL=http://127.0.0.1:8765/master-refs \
npx playwright test
```

## What to investigate first

| Failure | First place to look |
| --- | --- |
| Pages status is outside HTTP 200, or the response is invalid JSON | Check Pages availability, the configured publishing source, and the most recent deployment. |
| The label, schema, seed, run count, days, or domain inventory is wrong | Check the published file and the publisher's `daily-results-logs` artifact for incomplete evidence or a schema change. |
| The replays differ or `identical` is false | Check the golden run logs and `golden/summary.json` for the first differing day and field. A failed run blocks publication, so this can surface as an old commit or timestamp. |
| A hash is malformed or `days_sha256` differs | Compare the published day rows with the generated artifact. The checksum covers the compact JSON of the day rows with alphabetically sorted object keys. |
| The full published commit differs from `master` | Check the Pages workflow for a failed or slow build or deployment, including any superseded artifact messages. |
| The GitHub master SHA cannot be determined | Check GitHub and the reported HTTP status or Git response error. A failed lookup never confirms currency. |
| `generated_at` is invalid, in the future, or at least 36 hours old | Check whether GitHub Actions ran and deployed the latest scheduled replay. Check the timestamp in that run's artifact. |
