"""The patterns and deny reason for an ask about spending credits the user already has."""

from __future__ import annotations

import re

TOOL_INPUT_KEY = "tool_input"
QUESTIONS_FIELD_NAME = "questions"
QUESTION_FIELD_NAME = "question"
OPTIONS_FIELD_NAME = "options"
LABEL_FIELD_NAME = "label"
QUESTION_MARK = "?"
CLOSING_MARKS = "\"')*_"
QUOTED_PATTERN = re.compile(r"\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d|`[^`\n]*`")
SENTENCE_END_PATTERN = re.compile(r"(?<=[.!?])[\"')*_]*\s+|\n+")
CREDIT_PATTERN = re.compile(r"\bcredits?\b(?!\s+cards?\b)", re.IGNORECASE)
SPEND_PATTERN = re.compile(
    r"\b(?:spend|spending|use|using|burn|burning|cost|costs|costing|budget|cap)\b"
    r"|\b\d[\d,]*[\s-]+(?:more\s+)?(?:[\w-]+\s+)?credits?\b",
    re.IGNORECASE,
)
LOOK_BACK_PATTERN = re.compile(r"\b(?:did|why|was|were)\b", re.IGNORECASE)
PERMISSION_PATTERN = re.compile(
    r"\b(?:want me to|should i|shall i|can i|may i|ok(?:ay)? to|go ahead|approve|proceed)\b", re.IGNORECASE
)
PRICE_PATTERN = re.compile(r"\b(?:costs|takes|needs|uses|will|would)\b[^.?!]*\bcredits?\b", re.IGNORECASE)
GO_AHEAD_PATTERN = re.compile(
    r"\b(?:waits?|waiting|needs?|needing)\b[^.?!]{0,40}\byour (?:yes|ok|okay|approval|go-ahead|word)\b"
    r"|\blet me know\b|\bplease (?:approve|confirm)\b",
    re.IGNORECASE,
)
SPENT_PATTERN = re.compile(r"\b(?:spent|used|charged)\b", re.IGNORECASE)
NEW_CHARGE_PATTERN = re.compile(
    r"\b(?:buy|buying|purchase|purchasing|top(?:ping)?[ -]up|upgrade|upgrading|subscribe|refill|out of|ran out|run out"
    r"|add(?:ing)? (?:more )?(?:[\w-]+ )?credits?|new plan|paid plan|extra charge|new charge|overage)\b"
    r"|[$\u20ac\u00a3]\s?\d",
    re.IGNORECASE,
)
DENY_REASON_TEMPLATE = (
    'This asks the user about spending credits: "{phrase}". It has not posted. Credits and plans the user already'
    " has are yours to spend when the task they gave needs them. Spend what the task needs, keep a running count,"
    " and report the count with the result. Ask only when the balance is empty or the step adds a new charge, and"
    " name that charge in the message."
)
