#!/usr/bin/env python3
"""The Pages publisher refuses incomplete or unsuccessful replay evidence."""
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import publish_daily_results as publisher


COMMIT = "a" * 40
VERSION = "4.6.3.stable.official"


def golden_candidate():
    return {"seed": 20260727, "days": [
        {"day": day, "domain_hashes": {
            domain: {"hash": "18446744073709551615", "state_day": day, "scope": "fixture"}
            for domain in ("CLIMATE", "TRIGGER_INPUT", "IDEOLOGY", "EFFECT", "MODIFIER", "ECONOMY",
                           "EVENTS", "COUNTRY")
        }, "whole_economy_hash": "789", "chain": "not published"}
        for day in range(1, 9)
    ]}


def build(candidate):
    return publisher.build_daily_results(candidate, commit=COMMIT, godot_version=VERSION,
                                         generated_at="2026-11-28T00:00:00Z")


class DailyResultsTests(unittest.TestCase):
    def test_projects_successful_candidate(self):
        results = build(golden_candidate())
        self.assertEqual(list(range(1, 9)), [row["day"] for row in results["days"]])
        self.assertEqual({"day", "domain_hashes", "whole_economy_hash"}, results["days"][0].keys())
        self.assertEqual("18446744073709551615", results["days"][0]["domain_hashes"]["CLIMATE"])
        self.assertEqual("789", results["days"][0]["whole_economy_hash"])
        self.assertEqual((COMMIT, VERSION, 8, 2), tuple(results[key] for key in (
            "commit", "godot_version", "days_requested", "runs")))
        self.assertIs(results["identical"], True)
        canonical = json.dumps(results["days"], sort_keys=True, separators=(",", ":"))
        self.assertEqual(hashlib.sha256(canonical.encode()).hexdigest(), results["days_sha256"])

    def test_refuses_missing_or_invalid_days(self):
        rows = golden_candidate()["days"]
        for invalid in (rows[:-1], rows[::-1], [{"day": True}, *rows[1:]], [None, *rows[1:]], None):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "integer days"):
                build({"seed": 20260727, "days": invalid})

    def test_refuses_wrong_domain_set_even_with_eight_keys(self):
        candidate = golden_candidate()
        domains = candidate["days"][0]["domain_hashes"]
        domains["UNKNOWN"] = domains.pop("CLIMATE")
        with self.assertRaisesRegex(ValueError, "day 1: expected domains"):
            build(candidate)

    def test_refuses_invalid_hashes(self):
        for value in (None, 123, "", "12x", "123\n", "١٢٣"):
            with self.subTest(value=value):
                candidate = golden_candidate()
                candidate["days"][0]["domain_hashes"]["CLIMATE"]["hash"] = value
                with self.assertRaisesRegex(ValueError, "day 1 CLIMATE must be a digit-string hash"):
                    build(candidate)
        candidate = golden_candidate()
        candidate["days"][7]["whole_economy_hash"] = "invalid"
        with self.assertRaisesRegex(ValueError, "day 8 whole_economy_hash"):
            build(candidate)

    def test_refuses_wrong_seed(self):
        with self.assertRaisesRegex(ValueError, "seed 20260727"):
            build({**golden_candidate(), "seed": 0})

    def test_refuses_github_sha_from_another_checkout(self):
        with (patch.dict(publisher.os.environ, {"GITHUB_SHA": "b" * 40}),
              patch.object(publisher.subprocess, "check_output", return_value=COMMIT + "\n"),
              self.assertRaisesRegex(ValueError, "expected the full checked-out commit")):
            publisher.built_commit()

    def test_failed_second_run_leaves_no_site_even_when_first_candidate_exists(self):
        def fail_after_first_run(command, *, cwd, check):
            self.assertTrue(check)
            self.assertEqual("2", command[command.index("--runs") + 1])
            Path(command[command.index("--write-candidate") + 1]).write_text(json.dumps(golden_candidate()))
            raise subprocess.CalledProcessError(1, command)

        with (TemporaryDirectory() as temp,
              patch.object(publisher, "built_commit", return_value=COMMIT),
              patch.object(publisher.subprocess, "check_output", return_value=VERSION + "\n"),
              patch.object(publisher.subprocess, "run", side_effect=fail_after_first_run),
              patch("sys.stderr") as stderr):
            site = Path(temp) / "site"
            logs = Path(temp) / "logs"
            with patch("sys.argv", ["publish_daily_results.py", "--site", str(site), "--log-dir", str(logs)]):
                self.assertEqual(1, publisher.main())
            self.assertFalse(site.exists())
            self.assertIn("Daily results failed (exit 1)", stderr.write.call_args_list[0].args[0])

    def test_refuses_to_overwrite_a_previous_site(self):
        with TemporaryDirectory() as temp:
            site = Path(temp) / "site"
            site.mkdir()
            (site / "daily-results.json").write_text("old results")
            with self.assertRaisesRegex(ValueError, "use a fresh output directory"):
                publisher.publish(site, Path(temp) / "logs", "godot", import_project=False)
            self.assertEqual("old results", (site / "daily-results.json").read_text())

    def test_loads_shipped_index_html_template(self):
        html = publisher.load_index_html()
        self.assertIn("daily-results.json", html)
        self.assertIn("NONPRODUCTION", html)

    def test_refuses_missing_empty_or_invalid_index_template(self):
        with TemporaryDirectory() as temp:
            tmp = Path(temp)
            missing = tmp / "missing.html"
            with self.assertRaisesRegex(ValueError, "missing"):
                publisher.load_index_html(missing)
            empty = tmp / "empty.html"
            empty.write_text("   \n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "empty"):
                publisher.load_index_html(empty)
            invalid = tmp / "invalid.html"
            invalid.write_text("<html><body>no doctype or payload link</body></html>", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "not a valid daily-results page"):
                publisher.load_index_html(invalid)

    def test_publish_writes_both_json_and_index_html_on_success(self):
        def write_candidate(command, *, cwd, check):
            Path(command[command.index("--write-candidate") + 1]).write_text(
                json.dumps(golden_candidate()), encoding="utf-8")

        with (TemporaryDirectory() as temp,
              patch.object(publisher, "built_commit", return_value=COMMIT),
              patch.object(publisher.subprocess, "check_output", return_value=VERSION + "\n"),
              patch.object(publisher.subprocess, "run", side_effect=write_candidate)):
            site = Path(temp) / "site"
            logs = Path(temp) / "logs"
            with patch("sys.argv", ["publish_daily_results.py", "--site", str(site), "--log-dir", str(logs)]):
                self.assertEqual(0, publisher.main())
            self.assertEqual(publisher.load_index_html(), (site / "index.html").read_text(encoding="utf-8"))
            published = json.loads((site / "daily-results.json").read_text(encoding="utf-8"))
            self.assertEqual(COMMIT, published["commit"])
            self.assertIs(published["identical"], True)


if __name__ == "__main__":
    unittest.main()
