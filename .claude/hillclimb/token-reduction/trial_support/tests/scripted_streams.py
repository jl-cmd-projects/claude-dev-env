"""Build scripted ``stream-json`` sessions, eval roots and launchers for the runner tests."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from trial_support.launcher import LaunchOutcome, LaunchRequest

BASELINE_MODEL = "claude-fable-5-2"
SIDECHAIN_MODEL = "claude-haiku-5-5"
ANSWER_TEXT = "The budget is five.\nANSWER: 5"
ALL_USAGE_FIELDS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")
ALL_BILLED_FIELDS = ("inputTokens", "cacheCreationInputTokens", "cacheReadInputTokens", "outputTokens")


def assistant_event(
    message_id: str, model: str, all_counts: tuple[int, int, int, int], parent_tool_use_id: str | None = None
) -> dict[str, object]:
    return {
        "type": "assistant",
        "parent_tool_use_id": parent_tool_use_id,
        "message": {
            "id": message_id,
            "model": model,
            "content": [{"type": "text", "text": "working"}],
            "usage": dict(zip(ALL_USAGE_FIELDS, all_counts)),
        },
    }


def placeholder_event(message_id: str) -> dict[str, object]:
    return {
        "type": "assistant",
        "message": {
            "id": message_id,
            "model": "<synthetic>",
            "content": [{"type": "text", "text": "API Error: 529 overloaded"}],
            "usage": dict.fromkeys(ALL_USAGE_FIELDS, 0),
        },
    }


def billed_usage(all_events: list[dict[str, object]]) -> dict[str, dict[str, int]]:
    """Return the modelUsage map that agrees with the last snapshot of each message."""
    counts_by_message: dict[str, tuple[str, dict[str, int]]] = {}
    for each_event in all_events:
        message = each_event["message"]
        if message["model"] != "<synthetic>":
            counts_by_message[message["id"]] = (message["model"], message["usage"])
    model_usage: dict[str, dict[str, int]] = {}
    for each_model, each_usage in counts_by_message.values():
        each_totals = model_usage.setdefault(each_model, dict.fromkeys(ALL_BILLED_FIELDS, 0))
        for each_usage_field, each_billed_field in zip(ALL_USAGE_FIELDS, ALL_BILLED_FIELDS):
            each_totals[each_billed_field] += each_usage[each_usage_field]
    return model_usage


def terminal_event(model_usage: dict[str, dict[str, int]], final_text: str = ANSWER_TEXT, subtype: str = "success") -> dict[str, object]:
    return {
        "type": "result",
        "subtype": subtype,
        "is_error": subtype != "success",
        "num_turns": 3,
        "result": final_text,
        "usage": {"input_tokens": 0, "output_tokens": 0},
        "modelUsage": model_usage,
    }


def stream_text(all_events: list[dict[str, object]]) -> str:
    return "".join(json.dumps(each_event) + "\n" for each_event in all_events)


def agreeing_stream(all_assistant_events: list[dict[str, object]], final_text: str = ANSWER_TEXT) -> str:
    """Return a stream whose result event bills exactly what its requests carry."""
    init_event = {"type": "system", "subtype": "init", "model": BASELINE_MODEL}
    return stream_text([init_event, *all_assistant_events, terminal_event(billed_usage(all_assistant_events), final_text)])


def two_request_events() -> list[dict[str, object]]:
    return [
        assistant_event("msg_a", BASELINE_MODEL, (3, 100, 0, 1)),
        assistant_event("msg_a", BASELINE_MODEL, (3, 100, 0, 40)),
        assistant_event("msg_b", BASELINE_MODEL, (2, 30, 100, 25)),
    ]


@dataclass
class ScriptedLauncher:
    """Write one scripted stream per call and remember what each call saw."""

    all_streams: list[str]
    exit_code: int | None = 0
    workspace_edit: Callable[[Path], None] | None = None
    broker_account: str | None = "scripted-account"
    broker_report: dict[str, object] | None = None
    all_requests: list[LaunchRequest] = field(default_factory=list)
    all_workspace_listings: list[list[str]] = field(default_factory=list)

    def __call__(self, request: LaunchRequest) -> LaunchOutcome:
        self.all_requests.append(request)
        self.all_workspace_listings.append(
            sorted(each.relative_to(request.workspace).as_posix() for each in request.workspace.rglob("*"))
        )
        if self.workspace_edit is not None:
            self.workspace_edit(request.workspace)
        stream_index = min(len(self.all_requests) - 1, len(self.all_streams) - 1)
        request.stream_path.write_bytes(self.all_streams[stream_index].encode("utf-8"))
        if self.broker_report is not None:
            request.report_path.write_text(json.dumps(self.broker_report), encoding="utf-8")
        elif self.broker_account is not None:
            all_events = [{"type": "pick"}, {"type": "attempt", "account": self.broker_account, "status": "served"}]
            request.report_path.write_text(json.dumps({"product": "claude", "events": all_events}), encoding="utf-8")
        return LaunchOutcome(self.exit_code, 1.5)


@dataclass(frozen=True)
class ScriptedLaunch:
    """One launch's broker exit code, the stream it writes and the broker report it writes."""

    exit_code: int | None
    stream: str
    broker_report: dict[str, object]


@dataclass
class SequencedLauncher:
    """Play one scripted launch per call, repeating the last one, and remember each request."""

    all_launches: list[ScriptedLaunch]
    all_requests: list[LaunchRequest] = field(default_factory=list)

    def __call__(self, request: LaunchRequest) -> LaunchOutcome:
        self.all_requests.append(request)
        launch = self.all_launches[min(len(self.all_requests), len(self.all_launches)) - 1]
        request.stream_path.write_bytes(launch.stream.encode("utf-8"))
        request.report_path.write_text(json.dumps(launch.broker_report), encoding="utf-8")
        return LaunchOutcome(launch.exit_code, 1.5)


def build_eval_root(root: Path, task_count: int = 1) -> Path:
    """Write arms, tasks, a two-file fixture and an empty manifest under ``root``."""
    arm = {
        "harness": "claude-code",
        "arm": "baseline",
        "model": BASELINE_MODEL,
        "reasoning_effort": "high",
        "extra_cli_arguments": [],
        "prompt_prefix": "",
        "setting_sources": None,
        "max_turns": 60,
    }
    (root / "arms.json").write_text(json.dumps({"arms": [arm]}), encoding="utf-8")
    all_tasks = [
        {"task_id": f"task-{each}", "kind": "answer", "prompt": "Find the retry budget.", "accepted_answers": ["5"]}
        for each in range(1, task_count + 1)
    ]
    (root / "tasks.json").write_text(json.dumps({"tasks": all_tasks, "production_paths": ["pkg"]}), encoding="utf-8")
    (root / "fixture" / "pkg").mkdir(parents=True)
    (root / "fixture" / "pkg" / "retry.py").write_text("BUDGET = 5\n", encoding="utf-8")
    (root / "fixture" / "README.md").write_text("Fixture project.\n", encoding="utf-8")
    (root / "trials.jsonl").write_text("", encoding="utf-8")
    return root


def account_digest_of(account_name: str) -> str:
    return hashlib.sha256(account_name.encode("utf-8")).hexdigest()[:12]


def answer_grader(task: dict[str, object], final_message_text: str, workspace_path: Path, *all_clean_room_inputs: object) -> str:
    """Pass when the final line names the first accepted answer."""
    return "pass" if final_message_text.endswith(f"ANSWER: {task['accepted_answers'][0]}") else "fail"


def copy_arms_outside_the_ladder(source_arms_path: Path, root: Path) -> None:
    """Copy the committed arms that have no ladder step into ``root/arms.json``, so a test root needs no ``ladder.json``."""
    all_arms = json.loads(source_arms_path.read_bytes())["arms"]
    all_kept = [each_arm for each_arm in all_arms if "ladder_step" not in each_arm]
    (root / "arms.json").write_bytes(json.dumps({"arms": all_kept}).encode("utf-8"))
