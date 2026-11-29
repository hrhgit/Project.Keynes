#!/usr/bin/env python3
"""Publish the fixed-seed golden replay as a NONPRODUCTION Pages artifact."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from run_regression_checks import ROOT, run_check

LABEL = "NONPRODUCTION – Project.Keynes fixed-seed daily replay for synthetic monitoring"
SEED = 20260727
DAYS = list(range(1, 9))
RUNS = 2
DOMAINS = {"CLIMATE", "TRIGGER_INPUT", "IDEOLOGY", "EFFECT", "MODIFIER", "ECONOMY", "EVENTS", "COUNTRY"}
INDEX_TEMPLATE = Path(__file__).resolve().with_name("daily_results_index.html")


def load_index_html(template: Path = INDEX_TEMPLATE) -> str:
    """Read and validate the static Pages dashboard HTML template."""
    if not template.is_file():
        raise ValueError(f"index HTML template missing: {template}")
    html = template.read_text(encoding="utf-8")
    if not html.strip():
        raise ValueError(f"index HTML template is empty: {template}")
    lowered = html.lower()
    if "<!doctype html>" not in lowered or "<html" not in lowered or "daily-results.json" not in html:
        raise ValueError(f"index HTML template is not a valid daily-results page: {template}")
    return html


def digit_hash(value, field: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]+", value):
        raise ValueError(f"{field} must be a digit-string hash; got {value!r}")
    return value


def build_daily_results(candidate: dict, *, commit: str, godot_version: str, generated_at: str) -> dict:
    """Project the public schema from the existing checker's successful candidate."""
    if not isinstance(candidate, dict) or candidate.get("seed") != SEED:
        raise ValueError(f"golden candidate must be an object for seed {SEED}")
    rows = candidate.get("days")
    if (not isinstance(rows, list) or
            any(not isinstance(row, dict) or type(row.get("day")) is not int for row in rows) or
            [row["day"] for row in rows] != DAYS):
        raise ValueError(f"golden candidate must contain integer days {DAYS} in order")
    days = []
    for row in rows:
        day = row["day"]
        domains = row.get("domain_hashes")
        if not isinstance(domains, dict) or domains.keys() != DOMAINS:
            raise ValueError(f"day {day}: expected domains {sorted(DOMAINS)}; got {domains!r}")
        hashes = {}
        for domain, summary in domains.items():
            value = summary.get("hash") if isinstance(summary, dict) else None
            hashes[domain] = digit_hash(value, f"day {day} {domain}")
        days.append({"day": day, "domain_hashes": hashes,
                     "whole_economy_hash": digit_hash(row.get("whole_economy_hash"),
                                                      f"day {day} whole_economy_hash")})
    canonical_days = json.dumps(days, sort_keys=True, separators=(",", ":"))
    return {
        "label": LABEL, "schema": 1, "commit": commit, "generated_at": generated_at,
        "godot_version": godot_version, "seed": SEED, "days_requested": len(DAYS),
        "runs": RUNS, "identical": True, "days": days,
        "days_sha256": hashlib.sha256(canonical_days.encode("utf-8")).hexdigest(),
    }


def built_commit() -> str:
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    commit = os.environ.get("GITHUB_SHA", head)
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or commit != head:
        raise ValueError(f"expected the full checked-out commit {head}; got {commit!r}")
    return commit


def publish(site: Path, logs: Path, godot: str, *, import_project: bool) -> None:
    if site.exists() or site.is_symlink():
        raise ValueError(f"site already exists; use a fresh output directory: {site}")
    index_html = load_index_html()
    commit = built_commit()
    version = subprocess.check_output([godot, "--version"], cwd=ROOT, text=True).strip()
    if not version:
        raise ValueError(f"{godot} --version returned no version")
    logs.mkdir(parents=True, exist_ok=False)
    if import_project and not run_check(godot, "import", ["--editor", "--import"], logs):
        raise ValueError(f"Godot import failed; see {logs / 'import.log'}")
    with TemporaryDirectory(prefix="keynes-daily-results-") as work:
        candidate = Path(work).resolve() / "golden.json"
        subprocess.run([sys.executable, str(ROOT / "tools/ci/check_golden_determinism.py"),
                        "--runs", str(RUNS), "--godot", godot, "--log-dir", str(logs / "golden"),
                        "--write-candidate", str(candidate)], cwd=ROOT, check=True)
        generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        results = build_daily_results(json.loads(candidate.read_text(encoding="utf-8")),
                                      commit=commit, godot_version=version, generated_at=generated_at)

    site.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".daily-results-", dir=site.parent) as work:
        staged = Path(work) / "site"
        staged.mkdir()
        (staged / "daily-results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        (staged / "index.html").write_text(index_html, encoding="utf-8")
        staged.rename(site)
    print(f"Published {len(DAYS)} days from {RUNS} identical runs at {commit}: {site}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, required=True, help="new site output directory")
    parser.add_argument("--log-dir", type=Path, required=True, help="new diagnostic log directory")
    parser.add_argument("--godot", default=os.environ.get("GODOT_BIN", "godot"))
    parser.add_argument("--import", dest="import_project", action="store_true",
                        help="import a fresh Godot checkout before running the replay")
    args = parser.parse_args()
    try:
        publish(args.site.absolute(), args.log_dir.absolute(), args.godot, import_project=args.import_project)
    except subprocess.CalledProcessError as error:
        print(f"Daily results failed (exit {error.returncode}): {error.cmd!r}; logs: {args.log_dir}",
              file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(f"Daily results failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
