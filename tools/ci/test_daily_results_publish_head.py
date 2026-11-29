#!/usr/bin/env python3
"""A superseded or unverifiable build must never be eligible for Pages."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import check_daily_results_publish_head as gate

OLDER = "a" * 40
NEWER = "b" * 40


class PublishHeadTests(unittest.TestCase):
    def check(self, sha, **response):
        with (TemporaryDirectory() as tmp, redirect_stdout(StringIO()) as stdout,
              redirect_stderr(StringIO()) as stderr):
            output = Path(tmp) / "output"
            with (patch.dict(gate.os.environ, {"GITHUB_SHA": sha, "GITHUB_OUTPUT": str(output)}),
                  patch.object(gate.subprocess, "check_output", **response) as git):
                code = gate.main()
                if git.called:
                    self.assertIn("--exit-code", git.call_args.args[0])
                    self.assertEqual("refs/heads/master", git.call_args.args[0][-1])
            return code, output.read_text() if output.exists() else "", stdout.getvalue() + stderr.getvalue()

    def test_only_live_master_is_eligible(self):
        response = f"{NEWER}\trefs/heads/master\n"
        self.assertEqual((0, "current=true\n"), self.check(NEWER, return_value=response)[:2])
        code, output, log = self.check(OLDER, return_value=response)
        self.assertEqual((0, "current=false\n"), (code, output))
        self.assertIn(f"Skipping Pages publication: built {OLDER}; fork master is now {NEWER}", log)

    def test_master_is_checked_again_after_waiting_to_deploy(self):
        for live, eligibility in [(OLDER, "true"), (NEWER, "false")]:
            with self.subTest(live=live):
                self.assertEqual((0, f"current={eligibility}\n"), self.check(
                    OLDER, return_value=f"{live}\trefs/heads/master\n")[:2])

    def test_invalid_or_ambiguous_response_fails_without_output(self):
        row = f"{NEWER}\trefs/heads/master\n"
        for response in ("", f"{NEWER}\trefs/heads/master-backup\n", row + row, "not-a-sha\trefs/heads/master"):
            with self.subTest(response=response):
                code, output, log = self.check(NEWER, return_value=response)
                self.assertEqual((1, ""), (code, output))
                self.assertIn("unexpected Git response for refs/heads/master", log)

    def test_unreachable_remote_and_bad_event_sha_fail_without_output(self):
        code, output, log = self.check(NEWER, side_effect=subprocess.CalledProcessError(128, ["git"]))
        self.assertEqual((1, ""), (code, output))
        self.assertIn("Cannot verify fork master", log)
        code, output, log = self.check("short", return_value=f"{NEWER}\trefs/heads/master\n")
        self.assertEqual((1, ""), (code, output))
        self.assertIn("GITHUB_SHA must be a full SHA", log)


if __name__ == "__main__":
    unittest.main()
