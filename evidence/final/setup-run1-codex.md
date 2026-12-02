## Commit tested

`42440f5378c3ec6e7c6e8d7ac810518e14e096bd`

## Run record

| Step | Command | Exit code | Result |
|---|---|---:|---|
| 1 | `git clone https://github.com/hrhgit/Project.Keynes.git <scratch>/fresh/work/Project.Keynes` | Clone code not captured; wrapper exited 1 | Checkout completed all 12,569 files. The wrapper stopped afterward on a zsh variable error. |
| 1 | `git rev-parse HEAD` | 0 | Commit is the one listed above. |
| 2 | Read `README.md` through the line before “Original project README” | 0 | Read the top section; the marker is at line 86. |
| 3 | `python3 -m unittest discover -s tools/factory/tests -v` | 0 | `Ran 248 tests … OK`. |
| 3 | `python3 -m unittest discover -s tools/perf/tests -v` | 0 | `Ran 107 tests … OK`; output also included an argparse error line. |
| 3 | `python3 -m unittest discover -s tools/map_authoring/tests -v` | 0 | `Ran 16 tests … OK`. |
| 3 | `python3 tools/ci/check_doc_links.py` | 0 | `doc links ok; 8 known dead links remain in the baseline`. |
| 4 | `git submodule status` | 0 | Showed `-9e0650a…` for `gdext/godot-cpp`, meaning it was not initialized. |
| 4 | `git submodule update --init --recursive` | 0 | Initialized the submodule at `9e0650a0ae806367854d50342c4751690a09d521`. |
| 4 | `cd gdext && ./rebuild.sh` | 0 | Built both ARM64 macOS dylibs: debug (14 MB) and release (15 MB). The compiler emitted warnings, but both targets linked. |
| 4 | `/opt/homebrew/bin/godot --headless --path Project/project-keynes --script res://tests/runtime/runtime_economy_opcode_ack_test.gd` | 0 | Printed parse errors for undeclared `DCWorldExt`; the test did not pass, despite Godot returning 0. |
| 4 | `python tools/ci/run_regression_checks.py --import --roundtrip` | 0 | Completed successfully. It passed import, replay matrix, and the requested `runtime_economy_opcode_ack_test` (5.7 seconds); no `FAIL` or `ERROR` lines appeared. |

The final worktree status was clean; generated dylibs are ignored build outputs. I did not install packages or edit tracked project files.

## Gaps and issues

### README and docs

- The README says there are **245** factory tests; the command ran **248**. No workaround was needed; the suite passed.
- The README says **34** project rules; `AGENTS.md` says the full list has **33**. No setup workaround was needed.
- The link check’s exact output was `doc links ok; 8 known dead links remain in the baseline`. It exited 0 and did not print the link targets, so I did not try to resolve them.
- The docs give a broad `--import --roundtrip` runner, not a direct one-test command. Running the fallback test directly before import printed `Identifier "DCWorldExt" not declared` and `Failed to load script` while returning 0. The documented runner imported the project and then passed that same test; the workaround worked, but ran more checks than the requested single test.

### Environment and setup on this Mac

- The build guide specifies Godot **4.6.2**. `/opt/homebrew/bin/godot` and `Godot.app` are **4.6.3**; the other installed app is **4.7.2**. I used 4.6.3. The native build and documented regression run passed on it, but I did not verify with the guide’s exact 4.6.2 version.
- The task’s plain clone left the documented `godot-cpp` submodule uninitialized. The guide’s `git submodule update --init --recursive` command fixed it.
- My clone wrapper used `status` as a variable name; zsh reported `zsh:1: read-only variable: status` and the wrapper exited 1 after checkout completed. I then ran `git rev-parse HEAD` directly and confirmed the commit.

**Workspace side effect:** The regression runner itself wrote temporary logs and a site under macOS `/var/folders/...`, outside the requested workspace. I did not manually inspect or remove those files.

## Wall time and what remains

- Step 1, clone: about **10m 11s**
- Step 2, README: **under 1s**
- Step 3, quick checks: about **1m 06s**
- Step 4, docs, build, and headless checks: about **29m 43s**—within the 45-minute limit
- Overall, from clone start through final status check: about **41m 51s**

The requested macOS build and headless test completed. I did not run Godot 4.6.2 because it was not installed, or run GUI and other-platform exports, which were outside the requested checks. Logs from the build and Godot commands are in the workspace: [rebuild.log](<scratch>/fresh/work/rebuild.log), [godot-test.log](<scratch>/fresh/work/godot-test.log), and [doc-regression.log](<scratch>/fresh/work/doc-regression.log).

