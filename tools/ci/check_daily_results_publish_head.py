#!/usr/bin/env python3
"""Allow a Pages upload or deployment only while its commit is fork master."""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys

REPOSITORY = "https://github.com/hrhgit/Project.Keynes.git"
MASTER = "refs/heads/master"
SHA = r"[0-9a-f]{40}"


def is_current(commit: str) -> bool:
    if not re.fullmatch(SHA, commit):
        raise ValueError(f"GITHUB_SHA must be a full SHA; got {commit!r}")
    response = subprocess.check_output(
        ["git", "ls-remote", "--exit-code", "--refs", REPOSITORY, MASTER], text=True,
    )
    match = re.fullmatch(rf"({SHA})\t{MASTER}\n?", response)
    if not match:
        raise ValueError(f"unexpected Git response for {MASTER}: {response!r}")
    master = match[1]
    if master != commit:
        print(f"Skipping Pages publication: built {commit}; fork master is now {master}.")
        return False
    print(f"Pages publication eligible: built commit matches fork master {master}.")
    return True


def main() -> int:
    try:
        output = Path(os.environ["GITHUB_OUTPUT"])
        current = is_current(os.environ["GITHUB_SHA"])
        with output.open("a", encoding="utf-8") as stream:
            stream.write(f"current={'true' if current else 'false'}\n")
    except (KeyError, OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Cannot verify fork master for Pages publication: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
