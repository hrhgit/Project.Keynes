# Final challenge (Days 21–23): factory run and fresh setup

Captured Dec 1–2, 2026 (PST). Local paths are shortened to `~/`, temp paths to `<tmp>` / `<scratch>`.

## Factory run on a fresh ticket

Ticket [#101](https://github.com/hrhgit/Project.Keynes/issues/101): test that the economy save reader (`restore_ecp1`) refuses truncated and corrupted bytes. This closes the gap left on Day 16, where an Arnica SAST alert was judged a false positive by reading the bounds checks only.

| Run | Started | Where it stopped | Cause | What I did |
|---|---|---|---|---|
| 1 | 17:47 | before implementation (19:04) | `FileNotFoundError` for `docs/factory/qodo-rules.json`: since #90 the prompts read it, but the poller's sparse runner checkout held only `tools/factory/` and `.github/` | added `/docs/factory/` to both runners' sparse checkouts by hand, relabelled #101 |
| 2 | 19:55 | before implementation (20:11) | `OSError 63 File name too long`: a check log was named after a planned command listing five tests | fixed both bugs in [PR #103](https://github.com/hrhgit/Project.Keynes/pull/103) (3 Qodo rounds, 4 findings fixed, merged), relabelled #101 |
| 3 | 21:40 | finished: READY, merged by the PR lane | — | none |

Run 3 (`factory-run3-101.json`, `factory-poll-101.jsonl`): plan → implementation (checks pass) → Qodo local review round 1: 1 blocking finding (the refusal test compared only `state_hash()`; Codex now compares snapshot, ledger, receipts, authority mode and summaries, and checked that injected writes are caught) → round 2: 0 blocking → [PR #104](https://github.com/hrhgit/Project.Keynes/pull/104) at `719e552c3` → Qodo PR review complete on that head, 0 findings, CI green → PR lane merged it (`ceda089f0`, `factory-pr-lane-104.jsonl`). Native C++ was changed, rebuilt (Debug and Release) and its runtime check passed.

## Fresh setup

| File | What |
|---|---|
| `setup-run1-codex.md` | Fresh Codex session, clean clone of `42440f537`, README only. Quick checks passed; found no macOS full-build path in the README, a stale test count, and that `godot --script` before the first import prints `DCWorldExt not declared` yet exits 0 (`setup-run1-direct-godot-script.log`). |
| `setup-run2-agy.md` | Fresh Antigravity (Gemini) session, clean clone of the fixed README branch ([PR #102](https://github.com/hrhgit/Project.Keynes/pull/102)). No workarounds; 130 PASS / 0 FAIL (`setup-run2-regression_full.log`), one-test command PASS (`setup-run2-single_test.log`). |

`pr104-review-merge.png`: logged-out capture of PR #104 (Dec 2, ~01:30 PST): Qodo review 0/0/0, Qodo approved label, factory merge and its merge note.
