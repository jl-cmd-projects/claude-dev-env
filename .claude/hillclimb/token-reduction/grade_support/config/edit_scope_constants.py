"""Event keys and path spellings that ``grade_support.edit_scope`` reads."""

import re

SYSTEM_EVENT_TYPE = "system"
INIT_EVENT_SUBTYPE = "init"
SESSION_CWD_KEY = "cwd"
SESSION_SCRATCHPAD_KEY = "scratchpad_path"
ALL_LONG_UNC_PREFIXES = ("\\\\?\\UNC\\", "//?/UNC/")
ALL_LONG_PATH_PREFIXES = ("\\\\?\\", "//?/")
UNC_LEAD = "\\\\"
GIT_BASH_DRIVE_PATTERN = re.compile(r"/([A-Za-z])(?:/(.*))?", re.DOTALL)
