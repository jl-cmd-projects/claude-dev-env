"""End-to-end tests for the hardened single-source-of-truth handoff skill and packet contract."""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

SUITE_ROOT = Path(__file__).resolve().parent
SKILL_ROOT = SUITE_ROOT.parents[1]
PACKAGE_ROOT = SUITE_ROOT.parents[4]
PACKET_SCRIPT = PACKAGE_ROOT / "hooks" / "blocking" / "handoff_packet.py"

for each_path in (SUITE_ROOT, PACKAGE_ROOT / "hooks", PACKAGE_ROOT / "hooks" / "blocking"):
    if str(each_path) not in sys.path:
        sys.path.insert(0, str(each_path))

from handoff_checks import prompting, register, short_top
from handoff_checks.config.constants import FOLD_PATTERN
from handoff_checks.grading import _fallback_phrases_found

SPEC = importlib.util.spec_from_file_location(
    "handoff_packet_gate_e2e", PACKAGE_ROOT / "hooks" / "blocking" / "handoff_packet_gate.py"
)
assert SPEC and SPEC.loader
PACKET_GATE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PACKET_GATE)


def _sample_blocks() -> tuple[str, str]:
    sample_doc = (SKILL_ROOT / "reference" / "sample.md").read_text(encoding="utf-8")
    all_samples = [
        each_part.split("\n````", 1)[0]
        for each_part in sample_doc.split("````markdown\n")[1:]
    ]
    assert len(all_samples) == 2
    return all_samples[0], all_samples[1]


def _assert_top_and_clean(handoff_text: str) -> None:
    body = short_top.unwrapped(handoff_text)
    maybe_fold = re.search(FOLD_PATTERN, body, re.DOTALL | re.IGNORECASE | re.MULTILINE)
    verdicts, details = short_top.short_top_findings(
        {"required_identifiers": [], "plain_top_banned_terms": []}, body, maybe_fold
    )
    assert all(verdicts.values()), (verdicts, details)
    assert not _fallback_phrases_found(handoff_text)


def test_shipped_handoff_skill_is_single_source_with_no_retired_guides() -> None:
    skill_text = prompting.skill_with_linked_files(SKILL_ROOT / "SKILL.md")
    reference_files = sorted(
        each.name for each in (SKILL_ROOT / "reference").iterdir() if each.is_file()
    )
    assert reference_files == ["sample.md", "structure.md"]
    assert '<skill_file path="reference/structure.md">' in skill_text
    assert '<skill_file path="reference/sample.md">' in skill_text
    for retired_marker in (
        "reference/execution.md",
        "reference/language.md",
        "artificialanalysis.ai",
        "{model}",
        "{effort}",
        "Intelligence Index",
    ):
        assert retired_marker not in skill_text


def test_shipped_samples_pass_hardened_contract_and_packet_round_trip(tmp_path: Path) -> None:
    repo_sample, non_repo_sample = _sample_blocks()
    _assert_top_and_clean(repo_sample)
    repo_verdicts, repo_details = register.hardened_contract_findings(
        repo_sample, is_repository=True, has_ui_surface=True
    )
    assert all(repo_verdicts.values()), (repo_verdicts, repo_details)
    missing_shot, _ = register.hardened_contract_findings(
        repo_sample.replace("screenshots", "notes"), is_repository=True, has_ui_surface=True
    )
    assert missing_shot["ui_screenshot_proof"] is False

    _assert_top_and_clean(non_repo_sample)
    non_repo_verdicts, non_repo_details = register.hardened_contract_findings(
        non_repo_sample, is_repository=False
    )
    assert all(non_repo_verdicts.values()), (non_repo_verdicts, non_repo_details)

    notes_file = tmp_path / "office-move-bids.md"
    notes_file.write_text("Metro Movers: $7,400 Saturday.\n", encoding="utf-8", newline="\n")
    draft_path = tmp_path / "non_repo_draft.md"
    built_path = tmp_path / "non_repo_built.md"
    draft_path.write_text(
        non_repo_sample.replace("/tmp/office-move-bids.md", notes_file.as_posix()),
        encoding="utf-8",
    )
    assert subprocess.run(
        [sys.executable, str(PACKET_SCRIPT), "check", str(draft_path)],
        capture_output=True,
        text=True,
        check=False,
    ).returncode == 1
    assert subprocess.run(
        [sys.executable, str(PACKET_SCRIPT), "build", str(draft_path), "-o", str(built_path)],
        capture_output=True,
        text=True,
        check=False,
    ).returncode == 0
    assert subprocess.run(
        [sys.executable, str(PACKET_SCRIPT), "check", str(built_path)],
        capture_output=True,
        text=True,
        check=False,
    ).returncode == 0
    built_text = built_path.read_text(encoding="utf-8")
    assert built_text.index("<details><summary>Full detail</summary>") < built_text.index(
        "## Full contents of files referred to"
    ) < built_text.rindex("</details>")
    assert PACKET_GATE.deny_reason("mcp__hearthbot__reply", {"text": built_text}) is None
    built_verdicts, _ = register.hardened_contract_findings(built_text, is_repository=False)
    assert all(built_verdicts.values()), built_verdicts

    trailing_leak, _ = register.hardened_contract_findings(
        built_text + "\nNo commits exist here.\n", is_repository=False
    )
    assert trailing_leak["no_repo_boilerplate"] is False

    benign_prose = non_repo_sample.replace(
        "Metro Movers", "our downtown branches to merge vendor sheets"
    )
    benign_verdicts, _ = register.hardened_contract_findings(benign_prose, is_repository=False)
    assert benign_verdicts["no_repo_boilerplate"] is True

    hygiene_missing = repo_sample.replace(
        "- One shared upload path owns the behavior with zero duplicate or conflicting handlers or docs left in the repository.\n",
        "",
    ).replace("0 open pull requests.", "Two logs showed conflicting timestamps.")
    hygiene_verdicts, _ = register.hardened_contract_findings(
        hygiene_missing, is_repository=True, has_ui_surface=True
    )
    assert hygiene_verdicts["repo_hygiene"] is False


def test_legacy_bloated_baseline_patterns_fail_hardened_contract() -> None:
    legacy_non_repo = (
        "## What this does\n\nPick one vendor.\n\n"
        "<details><summary>Full detail</summary>\n\n"
        "## The goal\n\nDiscipline: SaaS vendor evaluation.\n\nEvaluate three vendors.\n\n"
        "## Open route\n\n"
        "| Owner and start | Model | Effort | First proof | Finish |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| Lead | claude-opus-4-6 | high | 2 min | 10 min |\n\n"
        "Check https://artificialanalysis.ai/leaderboards/models for Intelligence Index.\n\n"
        "## Where it stands\n\nNo git branches or pull requests exist.\n\n"
        "## What I built and tried\n\nCollected two quotes.\n\n"
        "## Done when\n\n- Deliver recommendation.\n\n</details>\n"
    )
    verdicts, details = register.hardened_contract_findings(legacy_non_repo, is_repository=False)
    assert verdicts["plain_fold"] is False
    assert verdicts["hard_boundaries"] is False
    assert verdicts["no_repo_boilerplate"] is False
    assert details["has_discipline_header"] is True
    assert details["prescription_bloat_hits"]
    assert details["repo_boilerplate_hits"]
