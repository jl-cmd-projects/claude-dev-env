import re

FENCE_OPEN_PATTERN: re.Pattern[str] = re.compile(r"^[\s>]*(`{3,}|~{3,})[ \t]*(\S*)(.*)$")
FENCE_PREFIX_CHARACTERS = " \t>"
FENCE_MARKER_GROUP = 1
INFO_STRING_GROUP = 2
INFO_TAIL_GROUP = 3
BACKTICK_FENCE_CHARACTER = "`"
