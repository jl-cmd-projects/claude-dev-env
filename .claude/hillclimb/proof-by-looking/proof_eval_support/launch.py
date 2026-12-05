"""Start each session through the account broker with tools allowed and a cost ceiling."""

from pathlib import Path

from proof_eval_support.config.constants import ALL_ALLOWED_TOOLS, RUN_BUDGET_USD
from session_eval_support import session
from session_eval_support.session import SessionRun, SessionSettings, brokered_words


def launch_words(report_path: Path, all_claude_words: list[str]) -> list[str]:
    """Return the broker command for one session that may run tools and may spend RUN_BUDGET_USD.

    ::

        launch_words(r, ["claude", "-p"])
        -> [python, account_broker.py, "run", ..., "--", "claude", "-p",
            "--allowedTools", "Bash,PowerShell,Read,...", "--max-budget-usd", "0.7"]

    Args:
        report_path: Where the broker writes its report.
        all_claude_words: The claude command and its arguments.

    Returns:
        The full argument list for subprocess.
    """
    return brokered_words(
        report_path,
        [
            *all_claude_words,
            "--allowedTools",
            ALL_ALLOWED_TOOLS,
            "--max-budget-usd",
            str(RUN_BUDGET_USD),
        ],
    )


def run_session(workspace: Path, prompt: str, settings: SessionSettings) -> SessionRun:
    """Run the prompt as one headless session in the workspace and read its stream.

    Args:
        workspace: The prepared workspace, used as the session's directory.
        prompt: The case's ask, sent on standard input.
        settings: The model, effort, turn cap and wall-clock ceiling.

    Returns:
        The stream, latency, exit code (None on timeout) and broker report.
    """
    return session.run_session(workspace, prompt, settings, launch_words)
