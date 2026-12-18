"""Configuration constants for the large-file fetch command."""

DRIVE_URL_TEMPLATE = "https://drive.usercontent.google.com/download?id={file_id}&export=download&confirm=t"
ALL_DRIVE_HOSTS = ("drive.google.com", "drive.usercontent.google.com")
PROBE_METHOD = "HEAD"
PROBE_URL_TEMPLATE = "{scheme}://{host}/"
TIMEOUT_SECONDS = 60
CHUNK_BYTES = 1048576
PARTIAL_SUFFIX = ".part"
CONTENT_TYPE_HEADER = "Content-Type"
PAGE_CONTENT_TYPE_PREFIX = "text/html"
ALL_UNSAFE_NAMES = frozenset({"", ".", ".."})
FETCHED_EXIT_CODE = 0
BLOCKED_HOST_EXIT_CODE = 3
NOT_SHARED_EXIT_CODE = 4
MISMATCH_EXIT_CODE = 5
UNSAFE_NAME_EXIT_CODE = 6
REACHABLE_LINE_TEMPLATE = "reachable: {host}"
BLOCKED_LEAD_LINE = (
    "These hosts did not answer. Ask the user to allow each one once in the environment's"
    " Network access setting, then run this command again:"
)
BLOCKED_HOST_LINE_TEMPLATE = "  {host}"
NOT_SHARED_LINE_TEMPLATE = (
    "not shared: {file_id} answered with {answer}. Turn on link sharing for it with the file"
    " connector's share tool, after the user's yes, then run this command again."
)
MISMATCH_LINE_TEMPLATE = (
    "mismatch: {file_id} gave {size} bytes with md5 {md5}; the metadata says {expected_size} bytes"
    " with md5 {expected_md5}. The partial file is removed."
)
FETCHED_LINE_TEMPLATE = "fetched: {path} {size} bytes, md5 matches, sha256 {sha256}"
REVOKE_LINE_TEMPLATE = "revoke: turn link sharing off for {file_id} with the file connector's share tool."
UNSAFE_NAME_LINE_TEMPLATE = "unsafe name: {name} is not a plain file name."
WEB_PAGE_ANSWER = "a web page"
STATUS_ANSWER_TEMPLATE = "HTTP {status}"
ALL_FILE_FIELD_NAMES = ("ID", "NAME", "SIZE", "MD5")
