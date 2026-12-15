"""Every ``packages/claude-dev-env`` file the account broker loads, for ``broker_digest``.

The pooled Codex files sit here beside ``constants.py``'s list. The grader's
imports never load this module, so adding a broker file leaves
``grader_digest`` as it was; an edit to ``constants.py`` would move it.
"""

from trial_support.config.constants import ALL_BROKER_SOURCE_PATHS

ALL_POOL_BROKER_SOURCE_PATHS = (
    "scripts/codex_pool_broker.py",
    "scripts/codex_pool_ledger.py",
    "scripts/codex_pool_policy.py",
    "scripts/dev_env_scripts_constants/codex_pool_constants.py",
)
ALL_BROKER_DIGEST_PATHS = tuple(
    sorted(ALL_BROKER_SOURCE_PATHS + ALL_POOL_BROKER_SOURCE_PATHS)
)
