"""Words that name a pull request create call, and the body headings advisory hooks read."""

PROOF_HEADING_PATTERN = r"^(#{1,6})[ \t]+proof in practice[ \t]*#*[ \t]*$"
NEXT_HEADING_PATTERN = r"^(#{1,6})[ \t]+\S"
WHAT_THIS_DOES_HEADING_PATTERN = r"^(#{1,6})[ \t]+what this does[ \t]*#*[ \t]*$"
ALL_GH_CREATE_WORDS = ["pr", "create"]
PULL_REQUEST_SCRIPT_NAME = "pull_request.py"
PULL_REQUEST_SCRIPT_CREATE_WORD = "create"
ALL_PYTHON_PROGRAM_NAMES = frozenset({"python", "python3", "py"})
