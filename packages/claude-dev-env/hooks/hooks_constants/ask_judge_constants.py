"""The two model checks ``blocking/ask_judge.py`` runs on a message to the user."""

from __future__ import annotations

from hooks_constants.stop_judge_constants import NEEDED_ASK_CRITERIA, NEEDLESS_ASK_EXAMPLES

HOOK_INPUT_PLACEHOLDER = "$ARGUMENTS"
JUDGE_TIMEOUT_SECONDS = 40
REASON_WORD_SEPARATOR = " "
MISSING_REASON = "The message check failed it and gave no reason."
ANSWER_QUOTING_RULE = "\n\nInside the JSON, quote with single quotes, never double quotes."
FAILING_ANSWER_PATTERN = r'"ok"\s*:\s*false'
BROKEN_REASON_PATTERN = r'"reason"\s*:\s*"(.+?)"?\s*(?:,\s*"ok"\s*:\s*false\s*)?\}'
ASK_CHECK_NAME = "needed ask"
CLAIM_CHECK_NAME = "claim source"
CHECK_NO_ANSWER_TEMPLATE = "ask judge: the {check} check gave no answer"
NO_VERDICT_LOG_MESSAGE = "ask judge: a judge answer held no verdict, so that check passed"
VERDICT_PASS_KEY = "ok"
VERDICT_REASON_KEY = "reason"
BROKEN_ANSWER_TAIL_PATTERN = r'["}]'
REVERSIBLE_ASK_PATTERN = (
    r"(?i)\b(?:should I|shall I|want me to|would you like me to)\s+(?:also\s+)?"
    r"(?:push|commit|continue|proceed|fix|run|rerun|retry|check|open|update|keep going)\b"
)
HARD_TO_UNDO_PATTERN = (
    r"(?i)\b(?:forc\w*|delet\w*|destroy\w*|drop\w*|remov\w*|wip\w*|reset\w*|overwrit\w*|"
    r"deploy\w*|publish\w*|releas\w*|send\w*|post\w*|merg\w*|secret\w*|permission\w*|"
    r"prod\w*|main|master|migrat\w*|pay\w*|purchas\w*)\b"
)
TOOL_INPUT_KEY = "tool_input"
REVERSIBLE_ASK_REASON = (
    "Needless ask: this asks leave for a routine step. Do it if your task already covers it "
    "and it can be undone, or name the refusal or gate that bars you."
)
SELF_CHECK_REMINDER = (
    "No signed-in judge can read this message, so check it yourself. Give each fact its "
    "source. If it asks the user for something that fits none of these, do that step "
    "yourself and do not ask again.\n\n" + NEEDED_ASK_CRITERIA
)

CLAIM_SOURCE_PROMPT = 'You check one chat message before it posts. The hook input JSON is: $ARGUMENTS\n\nRead the message prose in tool_input: the text, body, question, context, reason, and option fields. Find each claim the message states as fact about how code, a file, a tool, a service, a run, or a process behaves, what state it is in, or why something happened.\n\nA claim passes when the message carries evidence that shows it: inline code that quotes output, an exit code, a count, a log line, or a code line; a file:line reference; or a URL or markdown link to the run, file, pull request, or page. A pull request or commit link covers what that change does, what it blocks or lets through, and the state of its checks, also in the later sentences about that same change. The evidence may sit in another sentence of the same message when it covers that claim. A link to one thing does not cover a claim about something else.\n\nThese pass with no evidence: the author\'s own actions, done, in progress, or planned, with or without "I", including what the action is aimed at, such as "I\'m finding where the check failed"; a change the author made; a question; an instruction or request; a restatement of what the user said; and an option\'s consequence on a decision card.\n\nWhen every claim passes, return {"ok": true}. Otherwise return {"ok": false, "reason": "Facts with no source: 1. <first failing claim> 2. <second failing claim> ... For each, put the file:line, the quoted output, or the link that shows it in the message, run the check first, or leave the claim out. This check does not block: if the message posted, do not resend it, and apply this to what you write next."} List every failing claim, numbered in message order, never only the first.'

NEEDED_ASK_PROMPT = (
    'You check one message before it reaches the user. The hook input JSON is: $ARGUMENTS\n\nRead the prose in tool_input: the text, body, question, questions, header, options, context, reason, and card fields. Find each place where the message asks the user for something: approval, a go-ahead, a yes, a decision, a pick between options, an answer, a review, or a step for the user to take. A closing "Should I ...?", "Want me to ...?", an offer, choice buttons, "needs your yes", "waiting on you", and "let me know" all count as asks. Statements of what the agent did, is doing, or will do are not asks. A message with no ask passes.\n\n'
    + NEEDED_ASK_CRITERIA
    + '\n\n'
    + NEEDLESS_ASK_EXAMPLES
    + '\n\nWhen the message has no ask, or every ask fits 1 to 5, return {"ok": true}. Otherwise return {"ok": false, "reason": "Needless ask: <quote each needless ask>. The user does not need to answer it. Take the reversible step yourself, pick the default and say which you picked, or drop the offer. Ask only for what the user alone has, or what a named refusal or required gate bars you from doing, and name that refusal or gate in the message."}'
)
