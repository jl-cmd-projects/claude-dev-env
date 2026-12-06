"""Claude usage-limit openings the account broker matches."""

from __future__ import annotations

from dev_env_scripts_constants.claude_chain_constants import (
    ALL_LIMIT_NAMES_BY_KIND,
    ALL_USAGE_LIMIT_SIGNATURES,
    LIMIT_MESSAGE_OPENING,
    OUT_OF_CREDITS_MESSAGE_OPENING,
)


def test_should_build_one_signature_for_each_cli_limit_name() -> None:
    all_limit_names = [each_name for each_names in ALL_LIMIT_NAMES_BY_KIND.values() for each_name in each_names]

    assert [LIMIT_MESSAGE_OPENING + each_name for each_name in all_limit_names] == list(ALL_USAGE_LIMIT_SIGNATURES[: len(all_limit_names)])
    assert OUT_OF_CREDITS_MESSAGE_OPENING in ALL_USAGE_LIMIT_SIGNATURES


def test_should_leave_the_bare_limit_opening_out_of_the_signatures() -> None:
    assert LIMIT_MESSAGE_OPENING not in ALL_USAGE_LIMIT_SIGNATURES
    assert LIMIT_MESSAGE_OPENING.strip() not in ALL_USAGE_LIMIT_SIGNATURES
