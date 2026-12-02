# Project.Keynes — Software Factory (Qodo Hackathon 2026)

**Project.Keynes** is a procedural hex-world economy and civilization simulation built in **Godot 4.6** (GDScript UI/orchestration) and a **C++ GDExtension** (`gdext/`). The engineering effort in this fork focuses on migrating every simulated day's computation from the main thread to a single background executor under one strict invariant: **machine load must not change daily simulation results** (byte-identical daily outputs from the same seed, content, and sealed commands).

**Live Determinism & Factory Dashboard (GitHub Pages):** https://hrhgit.github.io/Project.Keynes/

> **Prior work & collaboration disclosure:** Project.Keynes is a pre-existing project started in August 2026 with collaborator [`HkingAuditore`](https://github.com/HkingAuditore/Project.Keynes), who agreed to its use in this hackathon. Only `hrhgit`'s and the factory's commits count. The Software Factory (`tools/factory/`, `docs/factory/`, `tools/perf/`, `monitoring/checkly/`, `AGENTS.md` hackathon rules, and the `hackathon/evidence` branch) was built and operated during the Qodo Hackathon (Nov 2026).

<p align="center">
  <img width="720" alt="Project.Keynes in-game overview: player settlement hex, coast, river valley, forests, hills, rain, and fog of war" src="https://github.com/hrhgit/Project.Keynes/raw/6a89f1163a3a33df2f131d1cde83529ff7dcf4ca/evidence/screenshots/keynes-01-overview.png" />
</p>

## How the Software Factory Works

Two independent `launchd` lanes poll every 600 seconds ([`docs/factory/README.md`](docs/factory/README.md)):

1. **Issue lane ([`tools/factory/run.py`](tools/factory/run.py)):** Claims the oldest GitHub Issue labelled `ready-for-agent`, verifies it passes the G0 gate (explicit acceptance criteria, no skip labels, valid `## Performance claim` syntax if present), runs baseline checks on `fork/master`, asks Codex for a read-only plan, implements in an isolated worktree, runs static guards + local regressions + macOS Debug/Release C++ rebuilds (`gdext/rebuild.sh`), runs Qodo local review, opens a PR, loops on Qodo PR findings up to 3 rounds, and computes a deterministic verdict in [`tools/factory/verdict.py`](tools/factory/verdict.py).
2. **PR lane ([`tools/factory/watch_prs.py`](tools/factory/watch_prs.py)):** Rebases/merges conflicting branches, sends Qodo blocking findings (`action_required` / `remediation_recommended`) back to Codex, runs the correctness-gated performance check ([`tools/perf/perf_change_check.py`](tools/perf/perf_change_check.py)) on PRs with a `## Performance claim`, and auto-merges only when Qodo's completed review covers the exact PR head (`review_complete: true`), CI is green, protected paths are untouched, and GitHub reports `MERGEABLE`.
3. **Production/output monitoring ([`monitoring/checkly/`](monitoring/checkly/)):** A GitHub Actions workflow runs a fixed-seed golden replay twice on every merge to `master` and daily, publishing [`daily-results.json`](https://hrhgit.github.io/Project.Keynes/daily-results.json) (nonproduction GitHub Pages). A scheduled Checkly MultiStep check verifies every 10 minutes that hashes, commit SHA, freshness, and SHA-256 checksum remain intact.

<p align="center">
  <img width="540" alt="Keynes Software Factory ticket-to-main workflow with quality gates, Qodo approval workflow, path guard, and Arnica scan" src="https://github.com/hrhgit/Project.Keynes/raw/86252fcdd2c647e8c3e2ca07fbca833ea48e4d3d/evidence/day16/factory-diagram.png" />
</p>

### Measured Factory Footprint (at `fork/master`)

- **58+ PRs merged** in `hrhgit/Project.Keynes` through the factory & review gates
- **34 project rules** mapped to enforcement in [`docs/factory/rule-coverage.md`](docs/factory/rule-coverage.md) (**14 active Qodo review rules** in [`docs/factory/qodo-rules.json`](docs/factory/qodo-rules.json), injected into every code-writing agent prompt)
- **248 factory unit & gate-refusal tests** ([`tools/factory/tests/`](tools/factory/tests/))
- **107 performance-tool tests** ([`tools/perf/tests/`](tools/perf/tests/))
- **16 map-authoring tests** ([`tools/map_authoring/tests/`](tools/map_authoring/tests/))
- **21 static architecture guards** & CI checks in [`.github/workflows/runtime-checks.yml`](.github/workflows/runtime-checks.yml)

## Quick Verification (No Godot Required)

You can verify the factory, quality gates, performance tooling, and documentation links locally with Python 3.12+:

```bash
python3 -m unittest discover -s tools/factory/tests -v
python3 -m unittest discover -s tools/perf/tests -v
python3 -m unittest discover -s tools/map_authoring/tests -v
python3 tools/ci/check_doc_links.py
```

## Full Build and Headless Tests (macOS, Apple Silicon)

Two fresh agent sessions followed these steps from a clean clone on Dec 1, 2026; the second ran this exact section with no workarounds (130 PASS, 0 FAIL). On an Apple Silicon Mac the clone took about 10 minutes and the build plus regressions 19–30 minutes. Plan for about 12 GiB of disk: the clone with history is about 9 GiB.

Prerequisites: Python 3.12+, Xcode command-line tools, [SCons](https://scons.org/) (`python3 -m pip install scons`), and Godot 4.6.x on `PATH` or in `GODOT_BIN` (for example `export GODOT_BIN=/Applications/Godot.app/Contents/MacOS/Godot`). The project pins Godot **4.6.2**; the run above used 4.6.3.

```bash
git clone --recurse-submodules https://github.com/hrhgit/Project.Keynes.git
cd Project.Keynes
# Already cloned without submodules? Run: git submodule update --init --recursive
(cd gdext && ./rebuild.sh)        # builds the Debug and Release GDExtension dylibs
python3 tools/ci/run_regression_checks.py --import --roundtrip
```

The last command runs the static guards and the tooling unit tests, imports the Godot project, then runs the headless regressions and a save/load round trip. It prints one `PASS`/`FAIL` line per test with the path of its log (under the system temp directory unless you pass `--log-dir`). Some passing tests print deliberate error lines from inputs they must refuse; only `FAIL` lines and the exit code matter.

To run one test after the project has been imported (the static guards run first, about 20 seconds in all):

```bash
python3 tools/ci/run_regression_checks.py tests/runtime/runtime_economy_opcode_ack_test.gd
```

Use the runner rather than calling `godot --script` directly. Before the first `--import`, Godot cannot see the native classes: it prints `Identifier "DCWorldExt" not declared` and still exits with code 0. The runner fails the test when the log shows script errors.

Windows and Web export steps are in [`docs/build-from-source.md`](docs/build-from-source.md) (Chinese). Repository rules and verification policy are in [`AGENTS.md`](AGENTS.md).

## Factory Documentation & Evidence Map

- [`AGENTS.md`](AGENTS.md) — Repository overview, verification commands, and house rules (including the 6 core enforced rules)
- [`docs/factory/README.md`](docs/factory/README.md) — Factory architecture, PR/Issue lanes, quality gates, commands, and known limits (English summary + Chinese spec)
- [`docs/factory/quality-gate.md`](docs/factory/quality-gate.md) — Definition of done enforced by [`tools/factory/tests/test_quality_gate.py`](tools/factory/tests/test_quality_gate.py)
- [`docs/factory/rule-coverage.md`](docs/factory/rule-coverage.md) — Mapping of all 34 project rules to linters, tests, Qodo rules, and factory gates
- [`docs/factory/qodo-rules.json`](docs/factory/qodo-rules.json) — 14 review-only Qodo rules synced via [`tools/factory/sync_rules.py`](tools/factory/sync_rules.py)
- [`docs/factory/corrections.md`](docs/factory/corrections.md) — Human corrections and root-cause fixes to factory behavior
- [`monitoring/checkly/`](monitoring/checkly/) — Synthetic monitor code & wire-format tests for `daily-results.json`
- [`hackathon/evidence` branch](https://github.com/hrhgit/Project.Keynes/tree/hackathon/evidence) — Immutable raw logs, review JSONs, counterfactual scripts, and screenshots for each challenge day

## Daily Hackathon Submissions (Days 1–20)

| Day | Challenge | Submission |
|---|---|---|
| Day 1 | Your factory's first delivery | [Comment](https://github.com/qodo-hackathon/software-factory-hackathon/discussions/2#discussioncomment-19725613) |
| Day 2 | Your factory, your rules | [Comment](https://github.com/qodo-hackathon/software-factory-hackathon/discussions/4#discussioncomment-19728558) |
| Day 3 | Connect your factory to the backlog | [Comment](https://github.com/qodo-hackathon/software-factory-hackathon/discussions/5#discussioncomment-19728560) |
| Day 4 | Automate your factory's first job | [Comment](https://github.com/qodo-hackathon/software-factory-hackathon/discussions/6#discussioncomment-19731108) |
| Day 5 | Make your factory self-improve | [Comment](https://github.com/qodo-hackathon/software-factory-hackathon/discussions/7#discussioncomment-19810637) |
| Day 6 | Ask your codebase before you build | [Comment](https://github.com/qodo-hackathon/software-factory-hackathon/discussions/8#discussioncomment-19810689) |
| Day 7 | Close the feedback loop | [Comment](https://github.com/qodo-hackathon/software-factory-hackathon/discussions/9#discussioncomment-19787469) |
| Day 8 | Review before you commit | [Comment](https://github.com/qodo-hackathon/software-factory-hackathon/discussions/10#discussioncomment-19814454) |
| Day 9 | Set up quality gates | [Comment](https://github.com/qodo-hackathon/software-factory-hackathon/discussions/11#discussioncomment-19819940) |
| Day 10 | Factory with verification | [Comment](https://github.com/qodo-hackathon/software-factory-hackathon/discussions/12#discussioncomment-19877457) |
| Day 11 | Make the reviewer yours | [Comment](https://github.com/qodo-hackathon/software-factory-hackathon/discussions/13#discussioncomment-19878100) |
| Day 12 | Give your factory the full picture | [Comment](https://github.com/qodo-hackathon/software-factory-hackathon/discussions/14#discussioncomment-19878564) |
| Day 13 | Teach your factory a new skill | [Comment](https://github.com/qodo-hackathon/software-factory-hackathon/discussions/15#discussioncomment-19880288) |
| Day 14 | Turn your quality gate into a workflow | [Comment](https://github.com/qodo-hackathon/software-factory-hackathon/discussions/16#discussioncomment-19888177) |
| Day 15 | Show your factory | [Comment](https://github.com/qodo-hackathon/software-factory-hackathon/discussions/17#discussioncomment-19992766) |
| Day 16 | Scan your repo with Arnica | [Comment](https://github.com/qodo-hackathon/software-factory-hackathon/discussions/18#discussioncomment-19913485) |
| Day 17 | What did your agent decide? | [Comment](https://github.com/qodo-hackathon/software-factory-hackathon/discussions/19#discussioncomment-19913486) |
| Day 18 | Turn a red build into useful feedback | [Comment](https://github.com/qodo-hackathon/software-factory-hackathon/discussions/20#discussioncomment-19915766) |
| Day 19 | What is your factory learning? | [Comment](https://github.com/qodo-hackathon/software-factory-hackathon/discussions/21#discussioncomment-19919202) |
| Day 20 | Monitor your factory's output | [Comment](https://github.com/qodo-hackathon/software-factory-hackathon/discussions/22#discussioncomment-19991681) |

---

<details>
<summary>Original project README (Chinese, pre-hackathon)</summary>

# Project.Keynes

一个基于 Godot 4.6 的程序化六边形世界模拟。

## 当前进度

| 模块 | 状态 |
|---|---|
| `geography` 地理与世界基础 | **v1 冻结** |
| `weather` 天气模拟 | **Phase 0~3 v9d 完工**（待启动 Phase 4：日出金边/伪体积感） |
| `economy` 经济 | **在建**（占位 + 边界设计） |
| `civ` 文明 / `unit` 单位 / `events` 事件 | 未规划 |

## 模块布局

源码全部在 `Project/project-keynes/scripts/`：

```
scripts/
├── main.gd                   # 入口（main.tscn 挂）
├── geography/                # 地图 / hex / 类型枚举 / 世界时钟
│   └── MODULE.md             # 对外只读字段契约 + 公共 API
├── weather/                  # 云场 / 锋面 / 风带 / 积雪
│   └── MODULE.md             # Phase 调参 rationale + 调用约束
├── economy/                  # 经济模块（待开工）
│   └── MODULE.md             # 边界声明 + MVP 草案
├── data/                     # *.tres 资源对应的 GDScript（profile + registry）
├── rendering/                # MapBaker / HexRenderer / WeatherLayer / PhysicalCirculationSolver
├── simulation/sus/           # Sliced Update Scheduler + Jobs
└── ui/                       # 调试控制台 / 图例
```

> **重要**：`data/`、`rendering/`、`simulation/`、`ui/` 路径被 `.tres` / `main.tscn` 硬绑，不要在 Godot 编辑器外移动它们。

## 新增模块开工流程

1. 在 `scripts/<module>/` 下建目录 + `MODULE.md`
2. `MODULE.md` 必须写：作用范围、依赖出向、对外公共类、不要直接调的内部方法
3. 实现时优先用 `class_name` 全局符号；只有 Godot 报"全局类未拾取"时才退回 `preload("res://scripts/<module>/...")`
4. 注册到 `MapGenerator` 或 SUS 时，用单向 wire-up（构造期注入），避免循环依赖

## 数据驱动

地形/植被/天气/世界预设全部是 `.tres`，见 `Project/project-keynes/data/README.md`。

## 项目级文档

长期生效、跨任务有效的开发指南，统一放在 `docs/` 目录：

- [`docs/architecture/current-state.md`](docs/architecture/current-state.md) ——
  Hot-Loop 开发宪章。**新增或修改任何 ≥ 1k 元素的循环前必读**。
  内含三条铁律、性能决策树、C++ / GDScript 双语 code pattern、
  反模式黑名单、SIMD/线程化触发条件、当前 hot path 性能档案。

> 临时性的、面向单个迁移/重构的设计文档放在 `.codebuddy/plan/<plan-name>/`，
> 不进 `docs/`。

## 历史决策

- 天气系统 Phase 0~3 的多轮调参备忘见 `~/.workbuddy/memory/2026-05-*.md`
- 早期重构计划在 `.codebuddy/plan/`

## 跑起来

打开 `Project/project-keynes/` 作为 Godot 4.6 项目，主场景 `scenes/main.tscn`。

## 构建

**新机器、换设备、或者要出安装包，先看 [`docs/build-from-source.md`](./docs/build-from-source.md)**，
里面有各平台工具链版本、原生扩展编译命令、Web/Android 导出步骤和新机器检查清单。

最短路径：

```bat
git clone --recurse-submodules <repo>   :: 子模块必须初始化，否则编不过
gdext\rebuild.bat                       :: Windows 原生扩展（关掉 Godot 再跑）
Build-Web.cmd                           :: Web 导出（需要 emsdk 4.0.20）
```

`WebBuild/`、`Build/` 是构建产物，**不进版本库**（pck 约 282 MB，超过 GitHub 单文件上限），
已加入 `.gitignore`；发布走 CI：`.github/workflows/web-build.yml` 构建后上传 artifact，
推 `v*` tag 时自动附加到 Release。

</details>
