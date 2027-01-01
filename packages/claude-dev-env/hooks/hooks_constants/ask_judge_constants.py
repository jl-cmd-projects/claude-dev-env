"""The two model checks ``blocking/ask_judge.py`` runs on a message to the user."""

from __future__ import annotations

import re

from hooks_constants.stop_judge_constants import NEEDED_ASK_CRITERIA, NEEDLESS_ASK_EXAMPLES

HOOK_INPUT_PLACEHOLDER = "$ARGUMENTS"
QUESTIONS_KEY = "questions"
QUESTION_TEXT_KEY = "question"
ANSWERS_KEY = "answers"
JUDGE_TIMEOUT_SECONDS = 40
REASON_WORD_SEPARATOR = " "
MISSING_REASON = "The message check failed it and gave no reason."
ASK_CHECK_NAME = "needed ask"
CLAIM_CHECK_NAME = "claim source"
JUDGE_NAME_TEMPLATE = "ask judge {check} check"
NO_VERDICT_LOG_MESSAGE = "the answer held no verdict"
VERDICT_PASS_KEY = "ok"
VERDICT_REASON_KEY = "reason"
VERDICT_OPENING_PATTERN = re.compile(rf'\{{\s*"(?:{VERDICT_PASS_KEY}|{VERDICT_REASON_KEY})"')
ALL_VERDICT_SCHEMA_FLAGS = (
    "--json-schema",
    '{"type":"object","properties":{"ok":{"type":"boolean"},"reason":{"type":"string"}},'
    '"required":["ok"]}',
)
REASON_PARAGRAPH_SEPARATOR = "\n\n"
SELF_CHECK_REMINDER = (
    "No judge gave a verdict on this message, so check it yourself. Give each fact its "
    "source. If it asks the user for something that fits none of these, do that step "
    "yourself and do not ask again.\n\n" + NEEDED_ASK_CRITERIA
)
QUOTED_PATTERN = re.compile(r"\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d|`[^`\n]*`")
SENTENCE_END_PATTERN = re.compile(r"(?<=[.!?])[\"')*_]*\s+|\n+")
QUESTION_END = r"\?[\"')*_]*$"
CREDIT_WORD = r"\bcredits?\b(?!\s+cards?\b)"
CREDIT_SPEND = (
    rf"(?=.*{CREDIT_WORD})(?=.*(?:\b(?:spend(?:ing)?|us(?:e|ing)|burn(?:ing)?|cost(?:s|ing)?|budget|cap)\b"
    r"|\b\d[\d,]*[\s-]+(?:more\s+)?(?:[\w-]+\s+)?credits?\b))"
)
CREDIT_SPEND_PATTERN = re.compile(CREDIT_SPEND, re.IGNORECASE | re.DOTALL)
CREDIT_ASK_PATTERN = re.compile(
    rf"{CREDIT_SPEND}(?!.*\b(?:did|why|was|were)\b).*{QUESTION_END}"
    rf"|(?=.*{CREDIT_WORD})(?!.*(?:\b(?:spent|used|charged)\b|{QUESTION_END})).*(?:\blet me know\b"
    r"|\b(?:waits?|waiting|needs?|needing)\b[^.?!]{0,40}\byour (?:yes|ok|okay|approval|go-ahead|word)\b"
    r"|\bplease (?:approve|confirm)\b)",
    re.IGNORECASE,
)
PERMISSION_PATTERN = re.compile(
    rf".*\b(?:want me to|should i|shall i|can i|may i|ok(?:ay)? to|go ahead|approve|proceed)\b.*{QUESTION_END}",
    re.IGNORECASE,
)
PRICE_PATTERN = re.compile(r"\b(?:costs|takes|needs|uses|will|would)\b[^.?!]*\bcredits?\b", re.IGNORECASE)
NEW_CHARGE_PATTERN = re.compile(
    r"\b(?:buy|buying|purchase|purchasing|top(?:ping)?[ -]up|upgrade|upgrading|subscribe|refill|out of|ran out|run out"
    r"|add(?:ing)? (?:more )?(?:[\w-]+ )?credits?|new plan|paid plan|extra charge|new charge|overage)\b"
    r"|[$\u20ac\u00a3]\s?\d",
    re.IGNORECASE,
)
CREDIT_DENY_TEMPLATE = (
    'This asks the user about spending credits: "{phrase}". It has not posted. Credits and plans the user already'
    " has are yours to spend when the task they gave needs them. Spend what the task needs, keep a running count,"
    " and report the count with the result. Ask only when the balance is empty or the step adds a new charge, and"
    " name that charge in the message."
)

CLAIM_SOURCE_PROMPT = 'You check one chat message before it posts. The hook input JSON is: $ARGUMENTS\n\nRead the message prose in tool_input: the text, body, question, context, reason, and option fields. Find each claim the message states as fact about how code, a file, a tool, a service, a run, or a process behaves, what state it is in, or why something happened.\n\nA claim passes when the message carries evidence that shows it: inline code that quotes output, an exit code, a count, a log line, or a code line; a file:line reference; or a URL or markdown link to the run, file, pull request, or page. A pull request or commit link covers what that change does, what it blocks or lets through, and the state of its checks, also in the later sentences about that same change. The evidence may sit in another sentence of the same message when it covers that claim. A link to one thing does not cover a claim about something else.\n\nThese pass with no evidence: the author\'s own actions, done, in progress, or planned, with or without "I", including what the action is aimed at, such as "I\'m finding where the check failed"; a change the author made; a question; an instruction or request; a restatement of what the user said; and an option\'s consequence on a decision card.\n\nWhen every claim passes, return {"ok": true}. Otherwise return {"ok": false, "reason": "Facts with no source: 1. <first failing claim> 2. <second failing claim> ... For each, put the file:line, the quoted output, or the link that shows it in the message, run the check first, or leave the claim out. This check does not block: if the message posted, do not resend it, and apply this to what you write next."} List every failing claim, numbered in message order, never only the first.'

NEEDED_ASK_PROMPT = (
    'You check one message before it reaches the user. The hook input JSON is: $ARGUMENTS\n\nRead the prose in tool_input: the text, body, question, questions, header, options, context, reason, and card fields. Find each place where the message asks the user for something: approval, a go-ahead, a yes, a decision, a pick between options, an answer, a review, or a step for the user to take. A closing "Should I ...?", "Want me to ...?", an offer, choice buttons, "needs your yes", "waiting on you", and "let me know" all count as asks. Statements of what the agent did, is doing, or will do are not asks. A message with no ask passes.\n\n'
    + NEEDED_ASK_CRITERIA
    + '\n\n'
    + NEEDLESS_ASK_EXAMPLES
    + '\n\nWhen the message has no ask, or every ask fits 1 to 5, return {"ok": true}. Otherwise return {"ok": false, "reason": "Needless ask: <quote each needless ask>. The user does not need to answer it. Take the reversible step yourself, pick the default and say which you picked, or drop the offer. Ask only for what the user alone has, or what a named refusal or required gate bars you from doing, and name that refusal or gate in the message."}'
)
