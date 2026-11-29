# Day 20 evidence: synthetic monitoring of Keynes' published daily replay

**Capability:** Keynes' product rule is that the same input produces the same daily results. After each merge to master, and daily at 06:23 UTC, a GitHub Actions workflow runs the fixed-seed golden replay twice. It uses seed 20260727, a 40x28 map and 8 days. The workflow publishes each day's eight domain hashes, the commit they were built from and whether both runs matched. The output is a **NONPRODUCTION** JSON page on GitHub Pages: <https://hrhgit.github.io/Project.Keynes/daily-results.json>.

**Check as code:** `monitoring/checkly/` on master, added in [PR 93](https://github.com/hrhgit/Project.Keynes/pull/93) and merged as `403d04a37`.

**Time window:** Times are UTC on 2026-11-29.

## Deployment (`live-daily-results.json`)

- The first Pages run, [46219042619](https://github.com/hrhgit/Project.Keynes/actions/runs/46219042619), succeeded at every build and deploy step.
- The live JSON:
  - built from commit `403d04a37`;
  - `identical: true`, `runs: 2`;
  - Godot 4.6.3;
  - `generated_at` 03:27:39.
- The 8 days of hashes on Linux CI match a local macOS replay of commit `61bcecbfb` exactly. Both `days_sha256` values begin `668a4682de1e`. Day 8 ECONOMY is `11203921870648868456` on both.

## Scheduled check (`checkly/`)

- Checkly MultiStep check "Keynes daily results are complete, deterministic and current":
  - runtime 2026.04, from us-east-1, every 10 minutes;
  - no retries;
  - failure and recovery email after 5 consecutive failed runs.
- The alert address comes from an environment variable at deploy time. It is not in the repository.
- The check asserts all of the following:
  - the label starts with NONPRODUCTION;
  - schema 1, seed 20260727, 8 days requested;
  - `identical === true` and `runs >= 2`;
  - days 1..8 in order;
  - every day has exactly the 8 domains, each with a digit-string hash;
  - `days_sha256` matches the SHA-256 it recomputes over the rows;
  - `generated_at` is under 36 hours old;
  - the page's commit equals master, read over Git smart HTTP.
- `npx checkly test` passed before deploying.
- `scheduled-runs.txt` lists 5 passing scheduled runs. The first was at about 03:33, the latest at 04:12:55.
- `scheduled-pass-0412.txt` holds the 04:12:55 result: passing, 1 attempt, 1.89 s, "1 passed".
- `both-checks-0337.txt` is a snapshot taken during the drill, with both checks side by side.

## Controlled failure (`drill/`)

- A separate temporary Checkly project held a copy of the check, with the same email route. `drill.diff` shows the differences:
  - the expected seed is set to 20260728 (the real value is 20260727);
  - the name starts with "DRILL";
  - it runs every minute so the 5-failure threshold arrives in about 5 minutes.
- Deployed at 03:29. Every run failed with `seed must be 20260728. Received 20260727.`
- `drill-failure-email.png`: the failure email arrived at the author's inbox at **03:33**. The account ID in the link is redacted.
- At 04:00 the seed was restored and the drill redeployed. `recovery-runs-0403.txt` shows 3 failing runs followed by passing runs.
- `drill-recovery-email.png`: the recovery email arrived at **04:01**.
- Then `npx checkly destroy` removed the drill project. `checks list` shows only the real check, passing.
- The real check and the page were never changed during the drill.

## Qodo review of the check (`qodo-pr93/`)

- `review-1-61bcecbfb.json`: 5 findings on the first version.
- `review-final-2098ecba4.json`: the final review is complete at the merged head and has 6 findings, all closed:
  - **5 implemented:**
    - `ecba859e`: architecture guard;
    - `7a1e16ce`: grace window used the commit date;
    - `ad5e9086`: deploy ordering;
    - `bac022d5`: REST rate limit;
    - `5271b01a`: guard list.
  - **1 dismissed:** `959a1d35` ("checksum differs") was dismissed as a false positive. Both sides already produce the same digest, and CI now runs a cross-language test that feeds Python output to the TypeScript check.
- CI was green when PR 93 merged.

## AI assistance

Codex wrote the publisher, workflow and check under Claude Code's direction. Claude Code drove the deploy, the drill and this write-up under the author's direction. Qodo reviewed PR 93.
