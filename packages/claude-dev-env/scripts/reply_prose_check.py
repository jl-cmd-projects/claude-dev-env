"""Check a draft reply or rendered report prose read as UTF-8 from standard input."""

from __future__ import annotations

import argparse
import sys

from banned_prose_words import find_banned_prose_words
from contrast_framing import find_contrast_framing


def reply_prose_findings(draft: str) -> list[str]:
    """Return the findings shared by the manual check and the Stop gate."""
    findings = [
        (line, column, f"contrast-framing: {form}")
        for line, column, form in find_contrast_framing(draft)
    ]
    findings.extend(
        (line, column, f"banned-word: {word}")
        for line, column, word in find_banned_prose_words(draft)
    )
    return [
        f"{each_line}:{each_column}: {each_message}"
        for each_line, each_column, each_message in sorted(findings)
    ]


def main() -> int:
    """Print each finding's location and rule without echoing the input.

    Returns:
        Zero for clean prose and one when a rule reports a finding.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        draft = sys.stdin.buffer.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        parser.error("expected UTF-8 prose on standard input")
    if not draft.strip():
        parser.error("expected nonempty prose on standard input")

    findings = reply_prose_findings(draft)
    for each_finding in findings:
        print(each_finding)
    return int(bool(findings))


if __name__ == "__main__":
    sys.exit(main())
