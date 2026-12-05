"""Run the proof-by-looking cases as fresh headless sessions and grade each one.

::

    python .claude/hillclimb/proof-by-looking/run.py --variant baseline
    python .claude/hillclimb/proof-by-looking/run.py --variant item

Variant ``baseline`` gives every session the global rules file from the commit
before the item. Variant ``item`` gives it the working-tree file. The file
reaches each workspace as ``AGENTS.md`` behind a ``CLAUDE.md`` that imports it,
the way the home ``CLAUDE.md`` imports the global file. Each case runs
``--reps`` times in a new git workspace copied from ``fixture/<case id>/``.
Rows land in ``<variant>/results.jsonl`` as each run finishes, tagged with a
run digest over the workspace files, the cases, the session settings and the
harness source. A rerun skips every (case, rep) already there under the same
digest. The runner starts a session only while the rows of every variant, plus
RUN_BUDGET_USD for each session still running, leave room for one more
RUN_BUDGET_USD under SPEND_CAP_USD. A session that leaves no result event,
such as one that timed out, is recorded as RUN_BUDGET_USD spent.
"""

import argparse
import json
import logging
import os
import sys
from collections import defaultdict
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

flow_directory = Path(__file__).resolve().parent
all_import_roots = [
    str(each_root)
    for each_root in (
        flow_directory,
        flow_directory.parent / "features-start-with-an-eval",
    )
]
sys.path[:0] = [
    each_root for each_root in all_import_roots if each_root not in sys.path
]

from proof_eval_support import grading
from proof_eval_support.config.constants import (
    ALL_KEPT_ENVIRONMENT_NAMES,
    ALL_SCRUBBED_ENVIRONMENT_PREFIXES,
    ALL_SESSION_ENVIRONMENT,
    CASES_FILE,
    COST_DECIMALS,
    DEFAULT_EFFORT,
    DEFAULT_MAX_TURNS,
    DEFAULT_MODEL,
    DEFAULT_PARALLEL,
    DEFAULT_REPS,
    DEFAULT_TIMEOUT_SECONDS,
    FAILURE_SPEND_CAP,
    FINAL_TEXT_LIMIT,
    FLOW_ROOT,
    GROUP_PICTURE,
    HOME_PATH_PATTERN,
    HOME_PLACEHOLDER,
    RUN_BUDGET_USD,
    SPEND_CAP_USD,
    STATE_FILE,
    SUMMARY_SEPARATOR,
)
from proof_eval_support.grading import ToolStep, grade_session, tool_steps
from proof_eval_support.records import step_records
from proof_eval_support.launch import run_session
from proof_eval_support.spend import SpendLedger, total_spend_usd
from proof_eval_support.workspace import (
    agents_bytes,
    prepare_workspace,
    workspace_files,
)
from session_eval_support.config.constants import (
    ERRORS_FILE_NAME,
    FAILURE_BROKER_WAIT,
    FIRST_TOOLS_PER_TURN,
    LATENCY_DECIMALS,
    MILLISECONDS_PER_SECOND,
    RESULTS_FILE_NAME,
    RUN_DIGEST_FIELD,
    STATUS_OK,
    TRACES_DIRECTORY_NAME,
    USAGE_ERROR_EXIT_CODE,
)
from session_eval_support.grading import wilson_interval
from session_eval_support.rows import (
    append_row,
    failure_row,
    open_errors,
    rows_for_install,
    select_cases,
    select_variant,
)
from session_eval_support.session import (
    SessionRun,
    SessionSettings,
    final_event,
    harness_sources,
    remove_workspace,
    run_digest,
    served_models,
    unscorable,
    write_trace,
)

logger = logging.getLogger(__name__)


def _parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", required=True)
    parser.add_argument("--cases", default="")
    parser.add_argument("--reps", type=int, default=DEFAULT_REPS)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--effort", default=DEFAULT_EFFORT)
    parser.add_argument("--max-turns", type=int, default=DEFAULT_MAX_TURNS)
    parser.add_argument("--timeout-s", type=int, default=DEFAULT_TIMEOUT_SECONDS)
    parser.add_argument("--parallel", type=int, default=DEFAULT_PARALLEL)
    parser.add_argument(
        "--label", default="", help="results folder name; defaults to the variant name"
    )
    return parser.parse_args()


def _scrub_environment() -> None:
    for each_name in list(os.environ):
        if (
            each_name.startswith(ALL_SCRUBBED_ENVIRONMENT_PREFIXES)
            and each_name not in ALL_KEPT_ENVIRONMENT_NAMES
        ):
            del os.environ[each_name]
    os.environ.update(ALL_SESSION_ENVIRONMENT)


def _cost_usd(final_by_field: dict[str, object]) -> float:
    return float(final_by_field.get("total_cost_usd") or 0)


@dataclass(frozen=True)
class RunPlan:
    """What every session in one variant run shares."""

    variant_directory: Path
    bytes_by_agents: bytes
    digest: str
    settings: SessionSettings


def _row_meta(
    final_by_field: dict[str, object], all_steps: list[ToolStep], plan: RunPlan
) -> dict[str, object]:
    return {
        "first_tools": [
            each_step.name
            for each_step in all_steps[: plan.settings.max_turns * FIRST_TOOLS_PER_TURN]
        ],
        "num_turns": final_by_field.get("num_turns"),
        "duration_s": round(
            float(final_by_field.get("duration_ms") or 0) / MILLISECONDS_PER_SECOND,
            LATENCY_DECIMALS,
        ),
        "effort": plan.settings.effort,
        "cost_usd": round(_cost_usd(final_by_field), COST_DECIMALS),
        RUN_DIGEST_FIELD: plan.digest,
    }


def _scored_row(
    case_by_field: dict[str, object],
    rep: int,
    session: SessionRun,
    plan: RunPlan,
) -> dict[str, object]:
    final_by_field = final_event(session.all_events) or {}
    all_steps = tool_steps(session.all_events)
    report_text = str(final_by_field.get("result", ""))
    return {
        "prompt_id": case_by_field["id"],
        "rep": rep,
        "prompt": case_by_field["prompt"],
        "tags": [case_by_field["group"], case_by_field["defect"]],
        "stop_reason": final_by_field.get("subtype"),
        "status": STATUS_OK,
        "grade": grade_session(case_by_field, all_steps, report_text),
        "final_text": HOME_PATH_PATTERN.sub(HOME_PLACEHOLDER, report_text)[
            :FINAL_TEXT_LIMIT
        ],
        "model": plan.settings.model,
        "served_models": served_models(final_by_field),
        "usage": final_by_field.get("usage"),
        "latency_s": round(session.latency_seconds, LATENCY_DECIMALS),
        "tool_calls": len(all_steps),
        "steps": step_records(all_steps),
        "meta": _row_meta(final_by_field, all_steps, plan),
    }


def _record_failure(
    case_by_field: dict[str, object],
    rep: int,
    plan: RunPlan,
    failure_class: str,
    failure_by_field: dict[str, object],
) -> None:
    append_row(
        plan.variant_directory / ERRORS_FILE_NAME,
        failure_row(case_by_field, rep, plan.digest, failure_class, failure_by_field),
    )


def _run_one(
    case_by_field: dict[str, object], rep: int, plan: RunPlan, ledger: SpendLedger
) -> None:
    if not ledger.hold():
        _record_failure(
            case_by_field,
            rep,
            plan,
            FAILURE_SPEND_CAP,
            {"detail": SPEND_CAP_USD, "cost_usd": 0},
        )
        return
    try:
        _run_held(case_by_field, rep, plan)
    finally:
        ledger.release()


def _failure_cost_usd(session: SessionRun, failure_class: str) -> float:
    final_by_field = final_event(session.all_events)
    if final_by_field is not None:
        return _cost_usd(final_by_field)
    return 0.0 if failure_class == FAILURE_BROKER_WAIT else RUN_BUDGET_USD


def _run_held(case_by_field: dict[str, object], rep: int, plan: RunPlan) -> None:
    workspace = prepare_workspace(
        workspace_files(str(case_by_field["id"]), plan.bytes_by_agents)
    )
    try:
        session = run_session(workspace, str(case_by_field["prompt"]), plan.settings)
    finally:
        remove_workspace(workspace)
    failure = unscorable(session, plan.settings)
    if failure is not None:
        cost = _failure_cost_usd(session, failure[0])
        _record_failure(
            case_by_field, rep, plan, failure[0], {"detail": failure[1], "cost_usd": cost}
        )
        return
    write_trace(case_by_field, rep, plan.variant_directory, session)
    append_row(
        plan.variant_directory / RESULTS_FILE_NAME,
        _scored_row(case_by_field, rep, session, plan),
    )


def _summary(all_rows: list[dict[str, object]], error_count: int) -> str:
    passes_by_case: dict[str, list[int]] = defaultdict(list)
    for each_row in all_rows:
        passes_by_case[each_row["prompt_id"]].append(each_row["grade"]["passed"])
    case_text = SUMMARY_SEPARATOR.join(
        f"{each_case} {sum(each_passes)}/{len(each_passes)}"
        for each_case, each_passes in sorted(passes_by_case.items())
    )
    all_picture = [
        each_row for each_row in all_rows if each_row["tags"][0] == GROUP_PICTURE
    ]
    picture_passes = sum(each_row["grade"]["passed"] for each_row in all_picture)
    low, high = wilson_interval(picture_passes, len(all_picture))
    return (
        f"{case_text} | picture {picture_passes}/{len(all_picture)} (95% CI {low:.2f}-{high:.2f})"
        f" | errors {error_count} | spend ${total_spend_usd():.2f}"
    )


def _pending_runs(
    all_cases: list[dict[str, object]], reps: int, plan: RunPlan
) -> list[tuple[dict[str, object], int]]:
    all_case_ids = {each_case["id"] for each_case in all_cases}
    all_done = {
        (each_row["prompt_id"], each_row["rep"])
        for each_row in rows_for_install(
            plan.variant_directory / RESULTS_FILE_NAME, plan.digest, all_case_ids
        )
    }
    return [
        (each_case, each_rep)
        for each_rep in range(reps)
        for each_case in all_cases
        if (each_case["id"], each_rep) not in all_done
    ]


def _wait_for(all_futures: list[Future[None]]) -> None:
    try:
        for each_future in all_futures:
            each_future.result()
    finally:
        for each_future in all_futures:
            each_future.cancel()


def _run_pending(
    all_pending: list[tuple[dict[str, object], int]], plan: RunPlan, parallel: int
) -> None:
    ledger = SpendLedger()
    with ThreadPoolExecutor(max_workers=parallel) as executor:
        _wait_for(
            [
                executor.submit(_run_one, each_case, each_rep, plan, ledger)
                for each_case, each_rep in all_pending
            ]
        )


def _plan(
    arguments: argparse.Namespace,
    variant_by_field: dict[str, str],
    all_cases: list[dict[str, object]],
) -> RunPlan:
    agents_file_bytes = agents_bytes(variant_by_field)
    settings = SessionSettings(
        arguments.model, arguments.effort, arguments.max_turns, arguments.timeout_s
    )
    bytes_by_path = {
        f"{each_case['id']}/{each_path}": each_bytes
        for each_case in all_cases
        for each_path, each_bytes in workspace_files(
            str(each_case["id"]), agents_file_bytes
        ).items()
    }
    bytes_by_path["cases.json"] = CASES_FILE.read_bytes()
    digest = run_digest(
        bytes_by_path,
        asdict(settings),
        harness_sources(Path(grading.__file__).parent, Path(__file__)),
    )
    return RunPlan(
        FLOW_ROOT / (arguments.label or arguments.variant),
        agents_file_bytes,
        digest,
        settings,
    )


def _headline(arguments: argparse.Namespace, plan: RunPlan, all_cases: list[dict[str, object]]) -> str:
    all_case_ids = {each_case["id"] for each_case in all_cases}
    all_rows = rows_for_install(plan.variant_directory / RESULTS_FILE_NAME, plan.digest, all_case_ids)
    all_errors = rows_for_install(plan.variant_directory / ERRORS_FILE_NAME, plan.digest, all_case_ids)
    return f"{arguments.variant}: {_summary(all_rows, len(open_errors(all_errors, all_rows)))}"


def main() -> int:
    """Run every pending (case, rep) for one variant and print the headline.

    Returns:
        Process exit status, zero once every pending run has finished.
    """
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    arguments = _parse_arguments()
    _scrub_environment()
    state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    try:
        variant = select_variant(state["variants"], arguments.variant)
        all_cases = select_cases(json.loads(CASES_FILE.read_text(encoding="utf-8")), arguments.cases)
    except ValueError as error:
        logger.error("%s", error)
        return USAGE_ERROR_EXIT_CODE
    plan = _plan(arguments, variant, all_cases)
    (plan.variant_directory / TRACES_DIRECTORY_NAME).mkdir(parents=True, exist_ok=True)
    _run_pending(_pending_runs(all_cases, arguments.reps, plan), plan, arguments.parallel)
    logger.info("%s", _headline(arguments, plan, all_cases))
    return 0


if __name__ == "__main__":
    sys.exit(main())
