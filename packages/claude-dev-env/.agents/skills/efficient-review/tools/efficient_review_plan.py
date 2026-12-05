"""Choose opus at high effort with the full profile on Claude, and defer elsewhere."""

from __future__ import annotations

from collections.abc import Mapping

from tools.config import efficient_review_constants as c


class ReviewPlanFatal(RuntimeError):
    """Raised when the review plan cannot be constructed."""


def plan_review(all_environment: Mapping[str, str]) -> dict[str, object]:
    """Return the runtime selection for one review.

    Args:
        all_environment: The process environment.

    Returns:
        Claude selects opus at high effort with the full profile. Every other
        runtime defers the model.
    """
    if _is_claude_runtime(all_environment):
        return _claude_plan()
    return {
        "runtime": c.RUNTIME_OTHER,
        "model": c.MODEL_DEFERRED,
        "profile": c.PROFILE_DEFERRED,
    }


def _is_claude_runtime(all_environment: Mapping[str, str]) -> bool:
    if any(all_environment.get(each_name) for each_name in c.ALL_OTHER_HOST_VARIABLES):
        return False
    return any(all_environment.get(each_name) for each_name in c.ALL_CLAUDE_HOST_VARIABLES)


def _claude_plan() -> dict[str, object]:
    return {
        "runtime": c.RUNTIME_CLAUDE,
        "model": c.STRONG_REVIEW_MODEL,
        "effort": c.STRONG_REVIEW_EFFORT,
        "profile": c.FULL_PROFILE_NAME,
        "command": [
            c.CLAUDE_EXECUTABLE,
            *c.ALL_FULL_PROFILE_ARGUMENTS,
        ],
        "environment": list(c.ALL_FULL_PROFILE_ENVIRONMENT),
    }
