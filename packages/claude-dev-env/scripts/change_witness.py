#!/usr/bin/env python3
"""Run old and new pull request code side by side and emit one witness verdict.

Exit status is 0 for SAFE, 1 for BROKEN, 2 for ERROR, and 3 for QUESTION.
"""

from __future__ import annotations

import sys

from pr_verification.witness.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
