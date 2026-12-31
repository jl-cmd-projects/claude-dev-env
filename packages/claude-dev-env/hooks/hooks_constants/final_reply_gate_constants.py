"""Constants for the final reply gate Stop hook."""

import re

HOOK_EVENT_NAME = "Stop"
LAST_ASSISTANT_MESSAGE_KEY = "last_assistant_message"
TRANSCRIPT_PATH_KEY = "transcript_path"
STOP_HOOK_ACTIVE_KEY = "stop_hook_active"
ALLOW_EXIT_CODE = 0
REWRITE_INSTRUCTION = " The user has read that reply, so leave it as it is and follow this rule from your next reply on."
NON_SPACE_TOKEN_PATTERN = re.compile(r"\S+")
ESCAPED_PUNCTUATION_PATTERN = re.compile(r"(?<!\\)(?:\\\\)*\\[!-/:-@\[\]^_`{-~]")
HARD_BREAK_PATTERN = re.compile(r"(?<!\\)(?:\\\\)*\\\Z")
CARRIAGE_RETURN_LINE_BREAK = "\r\n"
LINE_BREAK = "\n"
BACKTICK_RUN_PATTERN = re.compile(r"`+")
ALL_HTML_BLOCK_TAG_NAMES = (
    "address", "article", "aside", "base", "basefont", "blockquote", "body", "caption", "center",
    "col", "colgroup", "dd", "details", "dialog", "dir", "div", "dl", "dt", "fieldset",
    "figcaption", "figure", "footer", "form", "frame", "frameset", "h1", "h2", "h3", "h4", "h5",
    "h6", "head", "header", "hr", "html", "iframe", "legend", "li", "link", "main", "menu",
    "menuitem", "nav", "noframes", "ol", "optgroup", "option", "p", "param", "search", "section",
    "summary", "table", "tbody", "td", "tfoot", "th", "thead", "title", "tr", "track", "ul",
)
HTML_BLOCK_OPENER_PATTERN = re.compile(
    r"^ {0,3}(?:"
    r"(?P<raw><(?:pre|script|style|textarea)(?:[\s>]|$))"
    r"|(?P<comment><!--)"
    r"|(?P<instruction><\?)"
    r"|(?P<cdata><!\[CDATA\[)"
    r"|(?P<declaration><![A-Za-z])"
    r"|(?P<block></?(?:" + "|".join(ALL_HTML_BLOCK_TAG_NAMES) + r")(?:[\s>]|/>|$))"
    r")",
    re.IGNORECASE | re.MULTILINE,
)
ALL_HTML_BLOCK_CLOSER_PATTERNS = {
    "raw": re.compile(r"</(?:pre|script|style|textarea)>[^\n]*", re.IGNORECASE),
    "comment": re.compile(r"-->[^\n]*"),
    "instruction": re.compile(r"\?>[^\n]*"),
    "cdata": re.compile(r"\]\]>[^\n]*"),
    "declaration": re.compile(r">[^\n]*"),
    "block": re.compile(r"(?=\n[ \t]*\n)|\Z"),
}
BLOCK_BOUNDARY_PATTERN = re.compile(r"\n[ \t]*\n|\n(?= {0,3}(?:[-*+]|1[.)])[ \t]+\S)")
QUOTE_MARKER_PATTERN = re.compile(r"(?: {0,3}>[ \t]?)*")
QUOTE_MARKER = ">"
MASKED_BLOCK_TEXT = "\n\n"
HEADING_LINE_PATTERN = re.compile(
    r"^( {0,3}(?:#{1,6}(?:[ \t][^\n]*)?|=+[ \t]*|(?:-[ \t]*)+|(?:\*[ \t]*){3,}|(?:_[ \t]*){3,}))$",
    re.MULTILINE,
)
HEADING_AS_OWN_BLOCK = "\n\n\\1\n\n"
PARAGRAPH_SEPARATOR = "\n\n"
BACKSLASH = "\\"
BACKSLASHES_PER_LITERAL = 2
MASKED_CODE_TEXT = " "
FENCE_OPENER_PATTERN = re.compile(r"^ {0,3}(?:(`{3,})[^`\n]*|(~{3,})(?!~)[^\n]*)\n", re.MULTILINE)
FENCE_CLOSER_PREFIX = r"^ {0,3}"
FENCE_CLOSER_SUFFIX = r"*[ \t]*$"
WINDOWS_PATH_MESSAGE = (
    'Path "{path}" sits outside a code span. The terminal renders'
    " markdown and drops a backslash before punctuation, so a copied path"
    " points nowhere. Wrap the path in backticks."
)
QUOTED_LINE_PATTERN = re.compile(r"^ {0,3}>[^\n]*$", re.MULTILINE)
TRAILING_MARKUP_CHARACTERS = "*_)]\"'\u201d\u2019 \t\n"
QUESTION_MARK = "?"
STANDING_QUESTION_PATTERN = re.compile(
    r"\bquestion(?:\s+(?:on|about|for|of)(?:\s+[^\s.!?,;:]+){1,3})?\s+still\s+stands\b",
    re.IGNORECASE,
)
UNBRIEFED_QUESTION_MESSAGE = (
    "The reply ends on a question to the user, and this turn sent no question"
    " through the native question tool. The user may see only the closing line,"
    " so a question at the end of a reply reaches the user with no brief. First drop"
    " any ask for a go-ahead on reversible work, such as watching or babysitting a"
    " pull request you opened, and do that step yourself. Send a question only the"
    " user can answer through AskUserQuestion (Codex: request_user_input): put the"
    " context the user needs inside the question text, give two or three options, and put"
    " each option's effect in its description. A repeated open question goes"
    " through the tool again with its brief. From your next reply on, end each reply without such a question."
)
WRAP_UP_TOOL_NAME = "mcp__ccd_turn__wrap_up"
ALL_WRAP_UP_TEXT_KEYS = ("recap", "ask")
CLOSING_REPLY_WORD_CAP = 80
MASKED_CODE_WORD = " code "
DETAIL_REQUEST_PATTERN = re.compile(
    r"(?:^|[.!?]\s+)(?:(?:and|but|so|ok|okay|please)[,\s]+)?(?:why|describe)\b"
    r"|\b(?:please|you)\s+describe\b"
    r"|\btell\s+me\s+more\b|\bwhy\b[^.!?]{0,200}\?"
    r"|\b(?:know|understand|get|see|me|us|idea|curious|wonder|wondering|wait)\s+why\b"
    r"|\bexplanation\s+of\b|\b(?:need|want|like|get|me)\s+an\s+explanation\b"
    r"|\bdetailed\s+(?:explanation|answer|breakdown|report|write-?up|summary|walkthrough)\b"
    r"|\b(?:explain|how\s+does|walk\s+me\s+through|in\s+detail|elaborate"
    r"|deep\s+dive|break\s+(?:it\s+|this\s+)?down|full\s+(?:report|write-?up))\b",
    re.IGNORECASE | re.MULTILINE,
)
LINK_TARGET_PATTERN = re.compile(r"\]\([^)\s]*\)|<?https?://\S+")
CLAUSE_BOUNDARY_PATTERN = re.compile(r"[.!?;:,\n]+(?:\s|$)|\s+[-\u2013]\s+|^\s*[-*+]\s+|^\s*\d+[.)]\s+", re.MULTILINE)
CLAUSE_WORD_PATTERN = re.compile(r"[a-z0-9]+")
PROSE_WORD_PATTERN = re.compile(r"[^\W_]")
ALL_WORD_SUFFIXES = ("ing", "ed", "es", "s")
FINAL_SILENT_LETTER = "e"
MINIMUM_STEM_LENGTH = 3
ALL_CLAUSE_STOP_WORDS = frozenset(
    {
        "a", "an", "the", "is", "are", "was", "were", "be", "been", "being", "am", "i",
        "we", "you", "it", "its", "this", "that", "these", "those", "to", "of", "in",
        "on", "for", "and", "or", "with", "now", "has", "have", "had", "so", "as", "at",
        "by", "from", "my", "our", "your", "me", "us", "there", "here", "then", "also",
        "just", "still", "will", "can", "do", "does", "did",
    }
)
MINIMUM_SHARED_CLAUSE_WORDS = 3
REPEATED_CLAUSE_COVERAGE = 0.75
ALL_STEM_ES_ENDINGS = ("s", "x", "z", "ch", "sh")
LONG_CLOSING_REPLY_NOTE = (
    "Your last closing reply had {word_count} words outside code, and the cap is {word_cap}."
    " From now on, end a turn with the outcome and its proof in {word_cap} words or fewer,"
    " unless the user asks for detail or an explanation."
)
REPEATED_RECAP_NOTE = (
    'Your last closing reply repeated "{clause}" from that turn\'s wrap_up recap or ask.'
    " From now on, when a turn sends a recap, the closing reply holds only facts the recap"
    " and ask do not hold, or no text."
)
