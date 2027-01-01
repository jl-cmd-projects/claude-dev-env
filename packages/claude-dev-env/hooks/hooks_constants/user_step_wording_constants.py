"""Constants for the wording that says something waits on the user."""

import re

WORD_START = r"(?<![^\W_])"
WORD_END = r"(?![^\W_])"
LINK_TARGET_LIMIT = 256
LINK_TARGET_SPAN = "{0," + str(LINK_TARGET_LIMIT) + "}"
LINK_CLOSER = (
    r"\](?:\([^\s)]" + LINK_TARGET_SPAN + r"\)|\[[^\s\]]" + LINK_TARGET_SPAN + r"\])?"
)
PHRASE_GAP = r"[*_\[]{0,3}(?:" + LINK_CLOSER + r"[*_]{0,3})?\s+[*_\[]{0,3}"
PHRASE_GROUP = "phrase"
USER_STEP_PATTERN = re.compile(
    WORD_START
    + "(?=(?P<" + PHRASE_GROUP + ">"
    + (
        r"(?:needs?\s+your?"
        r"|need(?:ed|s)?\s+from\s+you"
        r"|wait(?:s|ing)?\s+(?:on|for)\s+your?"
        r"|blocked\s+on\s+you"
        r"|you(?:\s+still)?\s+need\s+to"
        r"|you(?:['’]ll|\s+will)\s+need\s+to"
        r"|for\s+you\s+to\s+(?:do|run|merge|approve|add|paste|click|decide|confirm|archive|sign|set)"
        r"|(?:let\s+me\s+know|tell\s+me|say)\s+when"
        r"|action\s+(?:needed|required))"
    ).replace(r"\s+", PHRASE_GAP)
    + WORD_END
    + "))",
    re.IGNORECASE,
)
ASK_PATTERN = re.compile(
    WORD_START
    + "(?=(?P<" + PHRASE_GROUP + ">"
    + (
        r"(?:please|for\s+you\s+to|want\s+me\s+to|let\s+me\s+know|(?:it['’]s|is)\s+your\s+call"
        r"|(?:can|could|may|should|shall)\s+(?:i|we)"
        r"|(?:do|would|will|can|could)\s+you"
        r"|ready\s+for\s+your|your\s+(?:approval|review|answer|decision|go-ahead)\s+is\s+(?:needed|required)"
        r"|you\s+(?:can|may)\s+(?:now\s+)?(?:merge|approve"
        r"|review(?!\s+(?:(?:the|its|their|all)\s+)?(?:logs?|receipts?|results?|outputs?|evidence|details?|screenshots?)\b)))"
    ).replace(r"\s+", PHRASE_GAP)
    + WORD_END
    + "))",
    re.IGNORECASE,
)
ASK_OPENER_PATTERN = re.compile(
    r"(?:(?:^|[.!?:]\s|(?<=\S)[ \t]+[\u2013\u2014-]\s|\u2014)[\s*_\-\d.)\[\]\"\u201c]*"
    r"(?=(?:approve|choose|decide|tell\s+me|say)\b"
    r"|(?:reply|pick)\s+(?:[\"\u201c*\[\d]|(?:with|yes|ready|to|one|an?|the|which)\b))"
    r"|(?:^|(?<!^\d)(?<!^\d\d)[.!?]\s|(?<=\S)[ \t]+[\u2013\u2014-]\s|\u2014)[\s*_\[\]\"\u201c]*"
    r"(?=(?:merge|review|confirm)\s+(?:it|this|that|the|both|pr|pull|#|\[)))(?P<" + PHRASE_GROUP + r">\w+)",
    re.IGNORECASE | re.MULTILINE,
)
QUESTION_END_PATTERN = re.compile(r"\?[!\"\u201d'\u2019\]*_)]*(?:\([^\s)]*\)[*_)]*)?(?=\s|$)")
ANSWERED_QUESTION_PATTERN = re.compile(
    r"(?:^|(?<=[.!?:]\s))(?P<heading>#|\*\*)?[^\w\n]*(?:what|why|how|where|when|which|who)\b"
    r"(?:(?!\bor\b|[.!?:]\s)[^\n])*?" + QUESTION_END_PATTERN.pattern
    + r"(?(heading)(?=\s+\S)|(?=[ \t]*\n?[ \t]*\S))",
    re.IGNORECASE | re.MULTILINE,
)
OPERATOR_ROUTE_PATTERN = re.compile(
    WORD_START
    + "(?=(?P<" + PHRASE_GROUP + ">"
    + (
        r"(?:your\s+(?:own\s+)?(?:local\s+)?(?:pc|computer|machine|laptop|workstation|mac)"
        r"|local\s+(?:worker|machine|computer)"
        r"|(?:run|do)\s+(?:it|this|that|them)\s+locally"
        r"|(?:service|server|worker|proxy|relay)\s+(?:that\s+)?you\s+(?:run|host|deploy|build)"
        r"|you\s+(?:run|host|deploy|build)\s+(?:a|an|your\s+own)\s+(?:\w+\s+){0,2}(?:service|server|worker|proxy|relay)"
        r"|(?:paste|give|send|provide)\b[^.!?\n]{0,60}?(?<![^\W_])(?:tokens?|secrets?|api\s+keys?|credentials?))"
    ).replace(r"\s+", PHRASE_GAP)
    + WORD_END
    + "))",
    re.IGNORECASE,
)
INABILITY_FINDING_VERBS = r"(?!\s+(?:reproduce|find|tell|see|rule|say|confirm|recall|think|imagine|explain|spot)\b)"
INABILITY_CLAIM_PATTERN = re.compile(
    WORD_START
    + "(?P<" + PHRASE_GROUP + ">"
    + (
        r"(?:(?:i|we)\s+(?:can['’]?t|cannot|can\s+not|could(?:n['’]t|\s+not))"
        r"|^(?:can['’]t|cannot|couldn['’]t))" + INABILITY_FINDING_VERBS
        + r"|(?:i|we)\s+(?:(?:am|are|was|were)\s+(?:unable|not\s+able|not\s+allowed)\s+to"
        r"|(?:was|were)n['’]t\s+able\s+to|won['’]t\s+be\s+able\s+to"
        r"|(?:have|had)\s+no\s+(?:way|route|access)\s+to"
        r"|(?:don['’]t|do\s+not)\s+have\s+(?:write\s+|read\s+)?(?:access|permission)\s+to)"
        r"|(?:i['’]m|we['’]re)\s+(?:unable|not\s+able|not\s+allowed)\s+to"
        r"|(?:i['’]ve|we['’]ve)\s+no\s+(?:way|route|access)\s+to"
        r"|no\s+way\s+for\s+(?:me|us)\s+to"
        r"|not\s+something\s+(?:i|we)\s+can\s+do"
        r"|(?:is|are|(?:it|that|this|which)['’]s)\s+read[-\s]only\s+for\s+(?:me|us)"
    ).replace(r"\s+", PHRASE_GAP)
    + ")"
    + WORD_END,
    re.IGNORECASE | re.MULTILINE,
)
INABILITY_DOUBLE_NEGATIVE_WORDS = frozenset({"nothing", "nobody", "if"})
CLAUSE_WORD_PATTERN = re.compile(r"(?<!\S)\S+")
WORD_RUN_PATTERN = re.compile(r"\S+")
EMPHASIS_MARKS = "*_"
MARKER_WORD_PATTERN = re.compile(r"[-+#>\d)(\[\]]*")
ALL_ABSENCE_WORDS = frozenset({"nothing", "none", "nobody"})
ALL_CLAUSE_OPENING_NEGATORS = frozenset({"no", "neither", "nor"})
THERE_WORD = "there"
ALL_THERE_VERBS = frozenset({"is", "are", "was", "were"})
ALL_LATE_NEGATORS = frozenset({"not", "never", "without"})
ALL_CONTRACTED_NEGATOR_ENDINGS = ("n't", "n’t")
ALL_NO_LONGER_WORDS = ("no", "longer")
MAXIMUM_WORDS_AFTER_LATE_NEGATOR = 3
NEGATED_TAIL_PATTERN = re.compile(
    r"(?:[^\S\n]|[*_]){0,8}[:\-–—](?:[^\S\n]|[*_]){0,8}"
    r"(?:none|nothing|n/a|no[^\S\n]+(?:action|step)s?)"
    r"(?:[^\S\n]+(?:needed|required|for[^\S\n]+now|at[^\S\n]+this[^\S\n]+time|right[^\S\n]+now))?"
    r"[*_]{0,3}[.!?]?[*_]{0,3}[^\S\n]*$",
    re.IGNORECASE | re.MULTILINE,
)
CLAUSE_BREAK_PATTERN = re.compile(r"[.!?,;:|\n]|\b(?:and|but|so|then|while)\b", re.IGNORECASE)
LINE_BREAK = "\n"
LINE_ENDING_PATTERN = re.compile(r"\r\n?")
ODD_LINE_END_PATTERN = re.compile(r"[\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029]")
CODE_SPAN_STAND_IN = "\ufffc"
CODE_SPAN_SPACE = " "
HTML_LITERAL_STAND_IN_TEXT = "\ufffd"
CLAUSE_LEAD_WINDOW_CHARACTERS = 240
BARE_IMPERATIVE_PATTERN = re.compile(r"say\s", re.IGNORECASE)
OPENER_MARKER_CHARACTERS = "-+#>.)([]*_0123456789"
ALL_INSTRUCTION_OPENERS = frozenset({(), ("please",), ("just",), ("please", "just")})
ALL_HTML_HIDDEN_TAGS = frozenset(
    {"script", "style", "template", "title", "textarea", "noscript", "code", "pre", "blockquote"}
)
ALL_HTML_INLINE_TAGS = frozenset(
    {
        "a", "abbr", "b", "bdi", "bdo", "big", "cite", "code", "data", "del", "dfn", "em", "font", "i", "img",
        "ins", "kbd", "label", "mark", "q", "s", "samp", "small", "span", "strike", "strong", "sub", "sup",
        "time", "tt", "u", "var", "wbr",
    }
)
HTML_LINE_BREAK_TAG = "br"
HTML_INPUT_TAG = "input"
HTML_INPUT_TYPE_ATTRIBUTE = "type"
HTML_CHECKBOX_INPUT_TYPE = "checkbox"
ALL_HTML_HEADING_TAGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6", "summary", "dt"})
HTML_SOURCE_SPACE_PATTERN = re.compile(r"[ \t\r\n\f]+")
HTML_SOURCE_SPACE = " "
HTML_BLOCK_SEPARATOR = "\n\n"
ALL_HTML_FILE_SUFFIXES = frozenset({".html", ".htm"})
ALL_SENT_TEXT_FILE_SUFFIXES = frozenset({".md", ".markdown", ".txt"}) | ALL_HTML_FILE_SUFFIXES
MAXIMUM_SENT_FILE_BYTES = 262144
BINARY_READ_MODE = "rb"
