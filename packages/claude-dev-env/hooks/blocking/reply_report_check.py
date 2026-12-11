"""Render workspace HTML linked in a closing reply and check the visible prose."""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from urllib.parse import unquote

HTML_LINK = re.compile(r"\]\((?:<([^<>\r\n]+)>|([^\s()<>]+))\s*\)")
URI_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]+:", re.IGNORECASE)
MAX_REPORT_BYTES = 512 * 1024
MAX_REPORTS = 2
RENDERER = Path(__file__).with_name("reply_report_render.cjs")


def report_violation(
    reply: str, workspace: Path, prose_findings: Callable[[str], list[str]]
) -> str | None:
    """Return the first render or prose finding for workspace HTML links."""
    checked_paths: set[Path] = set()
    for match in HTML_LINK.finditer(reply):
        target = unquote(re.split(r"[?#]", match.group(1) or match.group(2), maxsplit=1)[0])
        if not target.lower().endswith((".html", ".htm")):
            continue
        if URI_SCHEME.match(target) and not Path(target).drive:
            continue
        candidate = workspace / target
        if not candidate.is_relative_to(workspace) or ".." in candidate.relative_to(workspace).parts:
            continue
        try:
            report = candidate.resolve()
        except (OSError, ValueError):
            return "The HTML report path could not be resolved."
        if not report.is_relative_to(workspace) or report in checked_paths:
            continue
        if len(checked_paths) == MAX_REPORTS:
            return f"This reply links to more than {MAX_REPORTS} workspace HTML reports."
        checked_paths.add(report)
        label = report.relative_to(workspace).as_posix()
        try:
            if not report.is_file():
                return f"The linked HTML report is missing: {label}."
            with report.open("rb") as source:
                html = source.read(MAX_REPORT_BYTES + 1)
            if len(html) > MAX_REPORT_BYTES:
                return f"The linked HTML report exceeds {MAX_REPORT_BYTES} bytes: {label}."
            render = subprocess.run(
                ["node", str(RENDERER)], input=html, capture_output=True, timeout=15, check=False
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            return f"The browser check could not run for {label}: {error}."
        if render.returncode != 0:
            reason = render.stderr.decode("utf-8", errors="replace").strip()
            return f"The browser check failed for {label}: {reason or f'exit {render.returncode}'}."
        findings = prose_findings(render.stdout.decode("utf-8"))
        if findings:
            return f"The visible prose in {label} needs revision:\n" + "\n".join(findings)
    return None
