| Step | Exact Command | Exit Code | One-Line Result |
| :--- | :--- | :---: | :--- |
| 1. Clone | `git clone --recurse-submodules -b docs/fresh-setup-guide https://github.com/hrhgit/Project.Keynes.git <scratch>/fresh2/work/Project.Keynes` | `0` | Cloned repo + `gdext/godot-cpp` cleanly (75,520 + 14,867 objects; `.git` = 9.0 GiB). |
| 2a. Quick Verification (factory) | `python3 -m unittest discover -s tools/factory/tests -v` | `0` | `Ran 248 tests in 59.944s` — `OK` (248 PASS, 0 FAIL). |
| 2b. Quick Verification (perf) | `python3 -m unittest discover -s tools/perf/tests -v` | `0` | `Ran 107 tests in 0.052s` — `OK` (107 PASS, 0 FAIL). |
| 2c. Quick Verification (map authoring) | `python3 -m unittest discover -s tools/map_authoring/tests -v` | `0` | `Ran 16 tests in 0.900s` — `OK` (16 PASS, 0 FAIL). |
| 2d. Quick Verification (doc links) | `python3 tools/ci/check_doc_links.py` | `0` | `doc links ok; 8 known dead links remain in the baseline`. |
| 3a. Native C++ GDExtension build | `(cd gdext && ./rebuild.sh)` | `0` | Built Debug (14 MB) + Release (15 MB) arm64 dylibs; 38 compiler warnings, 0 errors. |
| 3b. Full headless regression suite | `python3 tools/ci/run_regression_checks.py --import --roundtrip` | `0` | 17 static guards (0 violations), 96 embedded Python unit tests (`59+14+8+11+4`, all `OK`), and **130 PASS / 0 FAIL** Godot runs (`import` + 128 regression tests + `game_save_roundtrip`; 0 shutdown leaks). |
| 4. Single-test runner | `python3 tools/ci/run_regression_checks.py tests/runtime/runtime_economy_opcode_ack_test.gd` | `0` | Re-ran 17 static guards + 96 Python tests (`OK`), then **1 PASS / 0 FAIL** (`runtime_economy_opcode_ack_test`, 3.7s, 0 shutdown leaks). |

*(All tracked files remained untouched and `git status --short` was completely clean at the end. Raw logs were saved under [logs/](<scratch>/fresh2/work/logs).)*

---

### 3. README Gaps vs. Mac-Specific Issues

**Blocking errors / required workarounds:** **None.** Every command in **Quick Verification (No Godot Required)**, **Full Build and Headless Tests (macOS, Apple Silicon)**, and the **one-test** example exited `0` on the first try with no workarounds required.

#### README Gaps / Minor Inaccuracies (Observed Directly)

1. **Multi-gigabyte clone size and time are unmentioned ([README.md](<scratch>/fresh2/work/Project.Keynes/README.md#L47-L52)):**
   - **What happened:** `git clone --recurse-submodules` downloaded ~9.0 GiB of `.git` objects (taking 9m 36s), and the built checkout consumed **12 GiB** on disk.
   - **Gap:** The README notes the ~30-minute build+regression time (actually ~19m 06s here), but does not warn a new contributor about the ~9–12 GiB download/disk requirement.
2. **Stated execution order in `run_regression_checks.py --import --roundtrip` is slightly off ([README.md](<scratch>/fresh2/work/Project.Keynes/README.md#L59)):**
   - **README says:** *"The last command imports the Godot project once, runs the static guards, then runs the headless regressions and a save/load round trip."*
   - **What actually happened:** It runs all static guards + 5 embedded Python unit-test suites (96 tests) **before** running `import`, then runs the 128 headless Godot regressions, then `game_save_roundtrip`.
3. **Single-test command overhead is unmentioned ([README.md](<scratch>/fresh2/work/Project.Keynes/README.md#L61-L65)):**
   - **What happened:** `python3 tools/ci/run_regression_checks.py tests/runtime/runtime_economy_opcode_ack_test.gd` re-runs all 17 static guards and 96 Python unit tests (~18.3s) before running the single 3.7s Godot test (22.04s total).
4. **Noisy negative-test error strings in passing output:**
   - **What happened:** Both `tools/perf/tests` (prints `python3 -m unittest: error: --min-idle must be in (0, 1]`) and `run_regression_checks.py` (prints `refusing to write a looser baseline` and `::error file=docs/x.md,line=1::...` from `check_doc_links` unit tests) emit scary-looking error lines to stdout/stderr during passing runs. No workaround needed, but potentially confusing to a first-time contributor.
5. **Log retention location and `GODOT_BIN` syntax are unspecified ([README.md](<scratch>/fresh2/work/Project.Keynes/README.md#L49-L59)):**
   - **Gap:** The README says *"keeps the logs"* without noting they go to the OS temp directory (e.g., `<tmp>`, printed per `PASS` line), and mentions `GODOT_BIN` without an example invocation (not needed on this Mac since `/opt/homebrew/bin/godot` was already on `PATH`).

#### Issues Specific to This Mac

- **None hit.** All prerequisites (`python3` 3.14.7, Xcode clang 21.0.0, `scons` 4.11.1 in `~/.local/bin`, and `godot` 4.6.3 in `/opt/homebrew/bin`) were already installed and on `PATH`. Because `scons` was already installed, the README's `python3 -m pip install scons` instruction was not exercised on this machine.

---

### 4. Wall Time per Step

| Step | Wall Time |
| :--- | :---: |
| 1. `git clone --recurse-submodules ...` | `576s` (9m 36s) |
| 2a. `python3 -m unittest discover -s tools/factory/tests -v` | `60.11s` (1m 00s) |
| 2b. `python3 -m unittest discover -s tools/perf/tests -v` | `0.15s` |
| 2c. `python3 -m unittest discover -s tools/map_authoring/tests -v` | `0.97s` |
| 2d. `python3 tools/ci/check_doc_links.py` | `0.14s` |
| 3a. `(cd gdext && ./rebuild.sh)` | `564.51s` (9m 25s) |
| 3b. `python3 tools/ci/run_regression_checks.py --import --roundtrip` | `581.34s` (9m 41s) |
| 4. `python3 tools/ci/run_regression_checks.py tests/runtime/runtime_economy_opcode_ack_test.gd` | `22.04s` |
| **Total (all commands combined)** | **`1805.26s` (~30m 05s)** |
| *(Build + full regression subset, Steps 3a + 3b)* | *`1145.85s` (~19m 06s)* |

