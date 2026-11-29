#!/usr/bin/env python3
"""Run the shipped Playwright spec against Python output and Git response fixtures."""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Thread

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tools/ci"))
from publish_daily_results import build_daily_results
from test_publish_daily_results import golden_candidate

GIT_MIME = "application/x-git-upload-pack-advertisement"
GIT_HEADER = b"001e# service=git-upload-pack\n0000"
FIXTURE_SHA = "a" * 40
OTHER_SHA = "b" * 40


def advertisement(*records):
    packets = []
    for record in records:
        data = record.encode()
        packets.append(f"{len(data) + 4:04x}".encode() + data)
    return GIT_HEADER + b"".join(packets) + b"0000"


def master(sha):
    # A different HEAD, a UTF-8 branch name, and a similarly named ref must not mask master.
    return advertisement(f"{OTHER_SHA} HEAD\0symref=HEAD:refs/heads/main\n",
                         f"{OTHER_SHA} refs/heads/données\n",
                         f"{OTHER_SHA} refs/heads/master-backup\n",
                         f"{sha} refs/heads/master\n")


def run(real_path: Path | None, check_live: bool):
    now = datetime.now(timezone.utc)
    page = build_daily_results(golden_candidate(), commit=FIXTURE_SHA, godot_version="fixture",
                               generated_at=now.isoformat())
    changed_hash = deepcopy(page)
    changed_hash["days"][-1]["domain_hashes"]["COUNTRY"] = "18446744073709551614"
    responses = {}

    def serve_json(name, value):
        responses[name] = (200, "application/json", json.dumps(value).encode())

    def serve_git(name, body):
        responses[name] = (200, GIT_MIME, body)

    serve_json("/python.json", page)
    serve_json("/changed.json", changed_hash)
    serve_json("/not-identical.json", {**page, "identical": False})
    serve_json("/stale.json", {**page, "generated_at": (now - timedelta(hours=48)).isoformat()})
    serve_git("/master", master(FIXTURE_SHA))
    serve_git("/other-master", master(OTHER_SHA))
    serve_git("/missing", advertisement(f"{FIXTURE_SHA} HEAD\0symref=HEAD:refs/heads/master\n",
                                      f"{FIXTURE_SHA} refs/heads/master-backup\n"))
    serve_git("/duplicate", advertisement(f"{FIXTURE_SHA} refs/heads/master\n",
                                         f"{OTHER_SHA} refs/heads/master\n"))
    serve_git("/truncated", master(FIXTURE_SHA)[:-7])
    serve_git("/missing-flush", master(FIXTURE_SHA)[:-4])
    serve_git("/wrong-protocol", b"000eversion 2\n0000")
    serve_git("/bad-length", GIT_HEADER + b"f00g" + master(FIXTURE_SHA)[len(GIT_HEADER):])
    serve_git("/bad-ref", advertisement("not-a-sha refs/heads/master\n"))
    serve_git("/zero-sha", master("0" * 40))
    serve_git("/trailing", master(FIXTURE_SHA) + b"unexpected")
    responses["/html"] = (200, "text/html", b"<title>GitHub unavailable</title>")
    responses["/unavailable"] = (503, "text/plain", b"GitHub unavailable")

    cases = [
        ("Python publisher → TypeScript checksum", "/python.json", "/master", None),
        ("changed numeric hash", "/changed.json", "/master", "Daily hash checksum mismatch"),
        ("identical false", "/not-identical.json", "/master", "Received identical=false"),
        ("old generated_at", "/stale.json", "/master", "Expected age >= 0 and < 36 hours"),
        ("master mismatch with no commit dates", "/python.json", "/other-master",
         f"Pages commit {FIXTURE_SHA} differs from GitHub master {OTHER_SHA}"),
        ("master ref missing", "/python.json", "/missing", "missing refs/heads/master"),
        ("duplicate master refs", "/python.json", "/duplicate", "duplicate refs/heads/master"),
        ("truncated advertisement", "/python.json", "/truncated", "invalid or truncated packet"),
        ("missing final flush", "/python.json", "/missing-flush", "missing final flush packet"),
        ("wrong protocol", "/python.json", "/wrong-protocol", "missing git-upload-pack v0 service header"),
        ("malformed packet length", "/python.json", "/bad-length", "invalid packet length"),
        ("malformed ref", "/python.json", "/bad-ref", "invalid ref record"),
        ("all-zero master SHA", "/python.json", "/zero-sha", "invalid zero SHA"),
        ("bytes after flush", "/python.json", "/trailing", "unexpected bytes after final flush packet"),
        ("HTML instead of Git response", "/python.json", "/html", "received text/html"),
        ("GitHub unavailable", "/python.json", "/unavailable", "received HTTP 503"),
    ]
    if real_path:
        raw = real_path.read_bytes()
        real = json.loads(raw)
        responses["/real.json"] = (200, "application/json", raw)
        serve_git("/real-master", master(real["commit"]))
        cases.append((f"real replay {real['commit']}", "/real.json", "/real-master", None))
        for label, path, _, diagnostic in cases[1:4]:
            mutant = deepcopy(real)
            if path == "/changed.json":
                old = mutant["days"][-1]["domain_hashes"]["COUNTRY"]
                mutant["days"][-1]["domain_hashes"]["COUNTRY"] = old[:-1] + ("1" if old[-1] == "0" else "0")
            elif path == "/not-identical.json":
                mutant["identical"] = False
            else:
                mutant["generated_at"] = (now - timedelta(hours=48)).isoformat()
            serve_json("/real" + path, mutant)
            cases.append((f"real replay, {label}", "/real" + path, "/real-master", diagnostic))
        if check_live:
            live = subprocess.check_output(["git", "ls-remote", "--exit-code", "--refs",
                "https://github.com/hrhgit/Project.Keynes.git", "refs/heads/master"], text=True).split()[0]
            expected = None if live == real["commit"] else f"differs from GitHub master {live}"
            cases.append(("live GitHub advertisement agrees with git ls-remote", "/real.json", None, expected))

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            status, content_type, body = responses.get(self.path, (404, "text/plain", b"unexpected route"))
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            for label, page_path, master_path, diagnostic in cases:
                env = {**os.environ, "DAILY_RESULTS_URL": base + page_path}
                env.pop("DAILY_RESULTS_MASTER_URL", None)
                if master_path:
                    env["DAILY_RESULTS_MASTER_URL"] = base + master_path
                result = subprocess.run(["npx", "playwright", "test", "--reporter=list"], cwd=HERE,
                                        env=env, capture_output=True, text=True)
                output = result.stdout + result.stderr
                expected_code = 1 if diagnostic else 0
                expected_text = diagnostic or "1 passed"
                if result.returncode != expected_code or expected_text not in output:
                    raise SystemExit(f"{label}: expected exit {expected_code} and {expected_text!r}\n{output}")
                actual_line = next(line.strip() for line in output.splitlines() if expected_text in line)
                print(f"{label}: exit {result.returncode}; {actual_line}", flush=True)
        finally:
            server.shutdown()
            thread.join()
    print(f"{len(cases)} monitor cases passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--real-json", type=Path, help="also test an actual publisher artifact")
    parser.add_argument("--live-master", action="store_true", help="also compare --real-json against live master")
    args = parser.parse_args()
    if args.live_master and args.real_json is None:
        parser.error("--live-master requires --real-json")
    run(args.real_json, args.live_master)
