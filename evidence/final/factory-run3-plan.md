## Fit

**Verified from source**

- **Economy owns ECP1.** `RuntimeEconomyPodAuthority` holds the state that `restore_ecp1` installs, along with the committed ledger and terminal receipts. In `POD_ACTIVE`, `NativeEconomyRuntime` runs the economy calculations against that same `OwnedState`. [Module map, lines 29–37](~/.keynes-factory/work/docs/architecture/module-map.md:29), [authority fields, lines 493–540](~/.keynes-factory/work/gdext/src/runtime_economy_pod.h:493), [state handoff, lines 277–307](~/.keynes-factory/work/gdext/src/native_simulation_host_economy.cpp:277).
- **Daily settlement runs on the background executor** in threaded builds. Unthreaded Web runs the same plan on the calling thread. Economy records the committed day and generation at the end of settlement, then the host publishes the completed ledger. [Current state, lines 55–72](~/.keynes-factory/work/docs/architecture/current-state.md:55), [settlement commit, lines 745–788](~/.keynes-factory/work/gdext/src/economy_runtime_publish.cpp:745), [ledger publication, lines 453–489](~/.keynes-factory/work/gdext/src/native_simulation_stage_economy.cpp:453).
- **ECP1 load validation runs on the calling thread.** The main-thread save binding requires a stopped worker and decodes the ECP1 section into a temporary authority. Inside `restore_ecp1`, the receipt-size check runs before receipt allocation. The restore commits at `_state = std::move(restored_state)`, after validation, and then installs the ledger, receipts, and snapshot. [Save binding, lines 1619–1648](~/.keynes-factory/work/gdext/src/world_ext_simulation_host_save.cpp:1619), [stopped-worker check, lines 93–105](~/.keynes-factory/work/gdext/src/native_simulation_host_persistence.cpp:93), [temporary authority, lines 793–840](~/.keynes-factory/work/gdext/src/native_simulation_host_persistence.cpp:793), [receipt check and restore commit, lines 528–614](~/.keynes-factory/work/gdext/src/runtime_economy_pod_save.cpp:528).

**Assumption** — I expect a test-only patch because the requested refusal paths return before installation. This was a read-only review. Debug and Release results are pending implementation.

## Reuse

- Use the existing `encoded` bytes, populated `restored` authority, and `state_hash_before_reject`. The self-test already rejects a rechecksummed save with invalid population-page links and checks that the ledger and receipts survive. Keep that case and add the requested byte-level cases alongside it. [Round trip, lines 473–515](~/.keynes-factory/work/gdext/src/runtime_economy_pod_selftest.cpp:473), [existing refusal test, lines 884–940](~/.keynes-factory/work/gdext/src/runtime_economy_pod_selftest.cpp:884).
- Reuse `write_u32_at` and `reseal`. `reseal` takes bytes with the old footer removed and appends the checksum using the project's existing `fnv1a` and `append_u64` helpers. [Fixture helpers, lines 822–845](~/.keynes-factory/work/gdext/src/runtime_economy_pod_selftest.cpp:822), [save helpers, lines 30–33 and 84–87](~/.keynes-factory/work/gdext/src/runtime_economy_pod_save_internal.h:84).

## Affected

- ECP1 is an optional section in the host's PKSR bundle. Production startup requires ECP2 when the bundle carries economy state. The relevant publication surfaces for a reader fix are the Economy ledger, terminal receipts, and snapshot ring. [Bundle writer, lines 1232–1255](~/.keynes-factory/work/gdext/src/native_simulation_host_persistence.cpp:1232), [startup restore, lines 665–687](~/.keynes-factory/work/gdext/src/native_simulation_host_startup.cpp:665), [snapshot installation, lines 559–614](~/.keynes-factory/work/gdext/src/runtime_economy_pod_save.cpp:559).
- The existing Godot binding calls the native self-test directly. Opcode ACK, POD, parity, and authority soak assert its result. The army personnel lane test reports it in the log. [Binding, lines 145–146](~/.keynes-factory/work/gdext/src/world_ext_bind_runtime.cpp:145), [forwarder, lines 140–148](~/.keynes-factory/work/gdext/src/world_ext_simulation_host_self_tests.cpp:140), [default regression list, lines 125–134](~/.keynes-factory/work/tools/ci/run_regression_checks.py:125), [army personnel lane test, lines 45–52](~/.keynes-factory/work/Project/project-keynes/tests/military/army_personnel_lane_admission_test.gd:45).

## Plan

1. Keep the successful round trip and older ABI coverage. Use the same populated `restored` object for every refusal. Check `false`, a fresh non-empty error, and the original `state_hash()` after each call. Report the case or prefix length on failure through the existing self-test error output.
2. Feed every strict prefix, from zero bytes through `encoded.size() - 1`, with its bytes exactly as cut from the original encoding.
3. Start each corruption case from a fresh copy. Flip one body byte with the checksum intact and expect `economy_pod_ecp1_checksum`. Recompute the checksum separately for the wrong marker, unsupported ABI, and mismatched receipt count. Assert `economy_pod_ecp1_header_invalid` for each of the first two, which share that code today, and `economy_pod_ecp1_receipt_size_mismatch` for the third. [Reader checks, lines 195–232](~/.keynes-factory/work/gdext/src/runtime_economy_pod_save.cpp:195), [receipt-size check, lines 528–533](~/.keynes-factory/work/gdext/src/runtime_economy_pod_save.cpp:528).
4. If a case exposes a partial write, move that write behind validation and report the fix in the PR. Preserve the ECP1 byte layout, ABI numbers, and error codes.
5. Run the existing callers with both the Debug and Release libraries. Use the per-library probe's temporary project setup to select each binary explicitly. Its stock fixture list does not call this self-test. [macOS probe, lines 24–35 and 52–80](~/.keynes-factory/work/tools/ci/check_macos_runtime_extension.py:52).

## Checks

`tools/ci/check_golden_determinism.py --runs 3`

## Questions

none