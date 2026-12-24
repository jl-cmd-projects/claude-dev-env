"""Names and limits for finding the model judge that the gates call."""

from __future__ import annotations

JUDGE_EXECUTABLE_NAME = "claude"
ALL_SIGN_IN_STATUS_WORDS = ("auth", "status")
SIGN_IN_STATUS_TIMEOUT_SECONDS = 10
SIGNED_IN_KEY = "loggedIn"
SIGN_IN_TEXT_ENCODING = "utf-8"
ALL_ACCOUNT_PICKER_PARTS: tuple[str, ...] = (".claude", "scripts", "account_broker.py")
ALL_ACCOUNT_CHOICE_WORDS: tuple[str, ...] = ("choose", "--product", "claude")
ACCOUNT_CHOICE_TIMEOUT_SECONDS: int = 30
