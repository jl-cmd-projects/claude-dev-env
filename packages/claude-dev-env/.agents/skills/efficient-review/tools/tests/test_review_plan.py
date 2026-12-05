"""The plan selects opus at high effort with full profile on Claude and defers elsewhere."""

from __future__ import annotations

import json
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[2]
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from tools.config import efficient_review_constants as c
from tools.efficient_review_plan import plan_review


FORBIDDEN_SNIPPETS = (
    "dispatch_repository",
    "dispatch_workflow",
    "dispatch_ref",
    "read_token",
    "results_branch",
    "account_broker",
    "urllib",
    "socket",
)


def test_should_select_strong_model_and_full_profile_on_claude() -> None:
    plan = plan_review({"CLAUDECODE": "1"})
    assert plan["runtime"] == "claude"
    assert plan["model"] == "opus"
    assert plan["effort"] == "high"
    assert plan["profile"] == "full"
    assert plan["command"] == ["claude", "-p", "--model", "opus", "--effort", "high"]
    assert plan["environment"] == []
    serialized = json.dumps(plan)
    assert "haiku" not in serialized
    assert "CLAUDE_CODE_DISABLE_CLAUDE_MDS" not in serialized
    assert "token" not in serialized
    assert "dispatch" not in serialized


def test_should_defer_the_model_when_the_runtime_is_not_claude() -> None:
    for each_environment in (
        {},
        {"CURSOR_AGENT": "1"},
        {"CODEX_HOME": "/tmp/codex"},
        {"CURSOR_AGENT": "1", "CLAUDECODE": "1"},
    ):
        plan = plan_review(each_environment)
        assert plan == {
            "runtime": "other",
            "model": "deferred",
            "profile": "deferred",
        }


def test_should_keep_dispatch_and_network_out_of_the_skill() -> None:
    all_texts = [
        each_path.read_text(encoding=c.TEXT_ENCODING)
        for each_path in SKILL_ROOT.rglob("*.py")
        if "tests" not in each_path.parts
    ]
    combined = "\n".join(all_texts)
    for each_snippet in FORBIDDEN_SNIPPETS:
        assert each_snippet not in combined


def test_should_require_fix_commit_reverification_in_review_docs() -> None:
    skill_docs = (
        SKILL_ROOT / "SKILL.md",
        SKILL_ROOT / "reference" / "criteria.md",
        SKILL_ROOT.parent / "pr-lifecycle" / "reference" / "review-loop-before-merge.md",
    )
    for each_doc in skill_docs:
        doc_text = each_doc.read_text(encoding=c.TEXT_ENCODING).lower()
        assert "need no second pass" not in doc_text, str(each_doc)
        assert "no second pass" not in doc_text, str(each_doc)
        assert "re-verify" in doc_text, str(each_doc)
