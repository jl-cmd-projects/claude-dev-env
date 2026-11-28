"""Constants for the proof-in-practice check on a new pull request."""

PROOF_HEADING_PATTERN = r"^(#{1,6})[ \t]+proof in practice[ \t]*#*[ \t]*$"
NEXT_HEADING_PATTERN = r"^(#{1,6})[ \t]+\S"
COMMAND_MARKER = "`"
LINE_SEPARATOR = "\n"
ALL_GH_CREATE_WORDS = ["pr", "create"]
ALL_GH_EDIT_WORDS = ["pr", "edit"]
PULL_REQUEST_SCRIPT_NAME = "pull_request.py"
PULL_REQUEST_SCRIPT_CREATE_WORD = "create"
PULL_REQUEST_SCRIPT_EDIT_WORD = "edit"
ALL_PYTHON_PROGRAM_NAMES = frozenset({"python", "python3", "py"})
PROOF_GUIDE_PATH = "~/.claude/docs/rule-guides/proof-before-pull-request.md"
MISSING_BODY_REASON = (
    "Pass the pull request body with --body or --body-file so this gate can read its"
    " 'Proof in practice' section. Read " + PROOF_GUIDE_PATH + " for what counts as proof."
)
MISSING_PROOF_REASON = (
    "This pull request body has no 'Proof in practice' section with the commands you ran."
    " Before you open a pull request, run the changed thing the way its user runs it,"
    " run the same scenario without the change, and quote the output lines that show"
    " the difference. For a hook, skill, rule, setting, prompt or output style, spawn"
    " each test session through the account broker. Then add a 'Proof in practice'"
    " heading to the body that lists each command in backticks, quotes the output, states"
    " the difference between the runs. Prove every part of the change before the pull"
    " request opens. When you cannot"
    " prove the change, leave the pull request unopened and tell the user what you could"
    " not run. Read " + PROOF_GUIDE_PATH + " for the full rule."
)
MISSING_CHECKED_PROOF_REASON = (
    "This pull request body has no 'Proof in practice' section that names a command."
    " Add a 'Proof in practice' heading that lists, in backticks, each command you ran"
    " to check the change, such as the test run that covers it, and quote the output"
    " lines that show the result. Read " + PROOF_GUIDE_PATH + " for the full rule."
)
LIVE_SURFACE_TIER_SENTENCE = (
    " Evidence tier: live, because this pull request changes {path}, a live surface."
    " A live proof is for behavior a test process cannot reproduce."
)
NO_DECLARED_SURFACES_TIER_SENTENCE = (
    " Evidence tier: live, because this pull request changes {path} and its base branch"
    " gives no readable .claude/live-surfaces.txt, so every path that is not a doc or a"
    " test is a live surface. A repository that lists its live surfaces in that file on"
    " its default branch lets other code pass with a test run."
)
UNREAD_FILE_LIST_TIER_SENTENCE = (
    " Evidence tier: live, because the gate could not read the full list of files this"
    " pull request changes. Run the call from a checkout of the head branch with origin"
    " fetched, or name the repository and head branch with --repo and --head, so the"
    " gate can set the tier from the changed files."
)
SHARED_COMMAND_TIER_SENTENCE = (
    " Evidence tier: live, because this command runs more than the pull request call,"
    " such as a cd, a commit or a checkout joined by &&, ;, ||, a pipe or a new line,"
    " so the gate cannot tell which files the call sends. Run the gh call alone, as a"
    " command of its own, from a checkout of the head branch or with --repo and --head,"
    " so the gate can set the tier from the changed files."
)
SHARED_COMMAND_EVAL_SENTENCE = (
    " This command runs more than the pull request call, so the gate cannot tell which"
    " files the call sends and cannot rule out a change to a file agents read or load."
    " Run the gh call alone, as a command of its own."
)
CODE_WITHOUT_LIVE_SURFACE_TIER_SENTENCE = (
    " Evidence tier: checked, because this pull request changes {path} and no changed"
    " path is a live surface. A test run counts as the command."
)
ONLY_DOCS_AND_TESTS_TIER_SENTENCE = (
    " Evidence tier: none, because every changed path is a doc or a test. Leave the"
    " 'Proof in practice' section out, or keep it with a command in backticks."
)
AGENT_SURFACE_EVAL_SENTENCE = (
    " This feature changes {path}, which agents read or load, so its behavior is agent"
    " behavior that only an eval measures."
)
UNREAD_FILE_LIST_EVAL_SENTENCE = (
    " The gate could not read the full list of files this pull request changes, so it"
    " cannot rule out a change to a file agents read or load."
)
CONTENTS_ENDPOINT_TEMPLATE = "repos/{repository}/contents/{path}?ref={reference}"
CONTENTS_QUERY = ".content"
DECLARED_SURFACES_FILE_ENCODING = "utf-8"
NEEDS_PROOF_SECTION_KEY = "needs_proof_section"
NEEDS_EVAL_SECTION_KEY = "needs_eval_section_for_a_feature"
INLINE_COMMAND_PATTERN = r"(?<!`)`([^`\n]+)`(?!`)"
CODE_FENCE_MARKER = "```"
FENCED_COMMAND_PROMPT = "$ "
UNITTEST_MODULE_NAME = "unittest"
PATH_WITH_LINE_PATTERN = r"^\S+:\d+(?:[-:]\d+)?$"
SINGLE_FILE_NAME_PATTERN = r"^\S*[/\\]\S*$|^[\w.-]+\.[A-Za-z0-9]+$"
ALL_PASSTHROUGH_PROGRAM_NAMES = frozenset({"tee", "tail", "head", "grep", "cat"})
ALL_TEST_RUNNER_COMMAND_PREFIXES = frozenset(
    {
        ("jest",),
        ("vitest",),
        ("mocha",),
        ("npm", "test"),
        ("npm", "t"),
        ("npm", "run", "test"),
        ("yarn", "test"),
        ("yarn", "run", "test"),
        ("pnpm", "test"),
        ("pnpm", "run", "test"),
        ("bun", "test"),
        ("npx", "jest"),
        ("npx", "vitest"),
        ("npx", "mocha"),
        ("go", "test"),
        ("cargo", "test"),
        ("deno", "test"),
        ("dotnet", "test"),
        ("unittest",),
    }
)
UNIT_TESTS_GUIDE_LINE = "Unit tests are welcome as extra evidence. The live run is the proof."
TEST_ONLY_PROOF_REASON = (
    "Every command under this pull request's 'Proof in practice' heading runs a test"
    " suite. The proof rule says: \"" + UNIT_TESTS_GUIDE_LINE + "\" Run the changed thing"
    " the way its user runs it, once without the change and once with it. List each"
    " command in backticks and quote the output lines that show the difference. Keep the"
    " test run in the section as extra evidence. Read " + PROOF_GUIDE_PATH + " for the full rule."
)
_LIST_MARKER = r"^\s*(?:(?:[-*>]|\d+[.)])\s*)*"
NOT_RUN_LINE_PATTERN = _LIST_MARKER + r"not (?:(?:yet|been) )*(?:run|ran|exercised|executed)(?![\w-])"
UNPROVEN_ADMISSION_PATTERN = (
    r"\b(?:not (?:(?:yet|been|fully) )*(?:proven|tested|verified)|unproven|untested|unverified)\b"
    r"|"
    + NOT_RUN_LINE_PATTERN
    + r"|\b(?:has|have)(?: not|n't) (?:yet )?been (?:run|exercised|executed)(?![\w-])"
)
MERGE_WORD_PATTERN = r"\bmerg(?:e|ed|es|ing)\b"
INLINE_CODE_SPAN_PATTERN = r"`[^`\n]*`"
BLOCKQUOTE_MARKERS = "> "
ALL_CODE_FENCE_MARKERS = ("```", "~~~")
NO_OUTS_GUIDE_PATH = "~/.claude/docs/rule-guides/no-outs.md"
UNPROVEN_PROOF_REASON = (
    "This pull request's 'Proof in practice' section says part of the change is not"
    " proven: \"{admission}\". Every part of the change is proven before the pull request"
    " opens. Run that part on the branch first and quote its output in the section. When"
    " no tool reaches it, leave the pull request unopened, or ask for no review of an open"
    " one, and tell the user what you could not run and which tool would make it"
    " possible. Read " + PROOF_GUIDE_PATH + " and " + NO_OUTS_GUIDE_PATH + " for the full rule."
)
OUT_HEADING_WORDS_PATTERN = r"(?:not covered|untested|unproven|skipped|known gaps|after merge|post-merge)\b"
MARKDOWN_PRESET = "commonmark"
ALL_MARKDOWN_EXTENSIONS = ("table", "strikethrough")
HEADING_OPEN_KIND = "heading_open"
INLINE_KIND = "inline"
HTML_BLOCK_KIND = "html_block"
TEXT_KIND = "text"
ALL_LINE_BREAK_KINDS = frozenset({"softbreak", "hardbreak"})
HTML_TAG_PATTERN = r"</?[A-Za-z][A-Za-z0-9-]*(?:[^>\"']|\"[^\"]*\"|'[^']*')*>"
HTML_COMMENT_PATTERN = r"<!--.*?-->"
HTML_CODE_ELEMENT_PATTERN = r"<(pre|code)(?=[\s/>])[^>]*>.*?</\1\s*>"
ALL_HIDDEN_HTML_PATTERNS = (HTML_COMMENT_PATTERN, HTML_CODE_ELEMENT_PATTERN)
WORD_SEPARATOR = " "
HTML_HEADING_PATTERN = r"<h[1-6]\b[^>]*>(.*?)</h[1-6]\s*>"
HTML_INLINE_KIND = "html_inline"
VENDORED_LIBRARIES_DIRECTORY_NAME = "_vendor"
OUT_HEADING_REASON = (
    "This pull request body has an out heading: \"{heading}\". A pull request proves every"
    " part of its change before it opens, so it lists nothing as not covered, untested,"
    " skipped or checked after the merge. Run each part on the branch and quote its output"
    " under 'Proof in practice'. A workflow that only runs on a schedule or a dispatch gets"
    " a run of its script from the branch, or a local run of the workflow. When no tool reaches a"
    " part, leave the pull request unopened and tell the user what you could not run. Read "
    + NO_OUTS_GUIDE_PATH + " for the full rule."
)
CHANCE_LABEL_PATTERN = r"\b(?:flak(?:e|es|y|iness)|hiccups?|timing bumps?)\b"
CONTEXT_CHANCE_LABEL_PATTERN = r"\b(?:transient(?:ly)?|intermittent(?:ly)?|one-off|spurious(?:ly)?)\b"
FAILURE_CONTEXT_PATTERN = (
    r"\b(?:re-?runs?|re-?ran|failure|failures\s+(?:was|were|is|are|seemed|seem|looked|look)"
    r"\s+(?:\w+\s+)?(?:transient|intermittent|one-off|spurious)"
    r"|ci\b[^\n]{0,120}?\b(?:failures?|failed|fails|failing|broke|crashed|errored|timed out"
    r"|(?:hit|reported|threw|raised|showed|gave|got|encountered|saw|had|ran into|produced|returned|logged)"
    r"[^\w\s]*(?:\s+\S+){0,4}?\s+errors?)"
    r"|(?:tests?|checks?|jobs?|builds?|steps?|runs?|workflows?|pipelines?)"
    r"\s+(?:failed|fails|failing|broke|crashed|errored|timed out))\b"
)
CHANCE_LABEL_REASON = (
    "This pull request body labels a failure as chance: \"{line}\". A failure has a cause."
    " Name the exact failing test or error line and the run ID, compare the failing log"
    " with a passing one, and say what differs. Quoted output and code names in backticks"
    " do not count. Read " + NO_OUTS_GUIDE_PATH + " for the full rule."
)
GIT_URL_SUFFIX = ".git"
REPOSITORY_PATH_SEPARATOR = "/"
REMOTE_LINE_FIELD_COUNT = 2
DEFERRED_PROOF_REASON = (
    "This pull request's 'Proof in practice' section mentions a merge: \"{deferral}\". Run that"
    " check on the branch before the review request and quote its output. Put a file or"
    " command name that contains merge in backticks. No proof step waits for the merge."
    " Read " + PROOF_GUIDE_PATH + " and " + NO_OUTS_GUIDE_PATH + " for the full rule."
)
EXISTING_WORK_HEADING_PATTERN = r"^(#{1,6})[ \t]+existing work[ \t]*#*[ \t]*$"
EXISTING_WORK_GUIDE_PATH = "~/.claude/docs/rule-guides/explore-thoroughly.md"
MISSING_EXISTING_WORK_REASON = (
    "This pull request body has no 'Existing work' section. Before you open a pull"
    " request, search for what already does the change in full or in part: repository"
    " code, open and merged pull requests, hooks, rules, skills, workflows, trackers and"
    " production config. Add an 'Existing work' heading to the body. Under it, list each"
    " piece you found with its link or file:line and what this pull request adds on top"
    " of it, or state that nothing was found and name the places you searched. When the"
    " search finds a piece that already does the change, stop and report it to the user"
    " before you open the pull request. Run the search-before-acting skill and read "
    + EXISTING_WORK_GUIDE_PATH
    + " for the full rule."
)
ALL_VISIBLE_FILE_SUFFIXES = (".html", ".htm", ".css", ".scss", ".tsx", ".jsx", ".vue", ".svelte")
PROOF_IMAGE_PATTERN = (
    r"!\[[^\]]*\]\([^)]+\)|https?://\S+?\.(?:png|jpe?g|gif|webp)\b"
    r"|https://claude\.ai/(?:code/)?artifact/[A-Za-z0-9-]+"
)
ALL_DEFAULT_BRANCH_REFERENCES = ("origin/HEAD", "origin/main", "main")
REMOTE_BRANCH_PREFIX = "origin/"
ALL_HEAD_FLAGS = frozenset({"--head", "-H"})
HEAD_FLAG_ASSIGNMENT_PREFIX = "--head="
ALL_BASE_FLAGS = frozenset({"--base", "-B"})
BASE_FLAG_ASSIGNMENT_PREFIX = "--base="
ALL_REPOSITORY_FLAGS = frozenset({"--repo", "-R"})
REPOSITORY_FLAG_ASSIGNMENT_PREFIX = "--repo="
GIT_TIMEOUT_SECONDS = 5
GH_TIMEOUT_SECONDS = 15
COMPARE_ENDPOINT_TEMPLATE = "repos/{repository}/compare/{base_branch}...{head_branch}"
PURE_RENAME_STATUS = "R100"
RAW_RECORD_PREFIX = ":"
RAW_RENAME_PATH_COUNT = 2
RAW_HEADER_FIELD_COUNT = 5
RAW_RENAME_STATUS_LETTER = "R"
ALL_RAW_TWO_PATH_STATUS_LETTERS = (RAW_RENAME_STATUS_LETTER, "C")
COMPARE_FILE_STATUS_QUERY = (
    '.files[] | [(if .status == "renamed" and .changes == 0 then "'
    + PURE_RENAME_STATUS
    + '" else .status end), (.previous_filename // ""), .filename] | @json'
)
COMPARE_FILE_LIST_LIMIT = 300
REPOSITORY_ENDPOINT_TEMPLATE = "repos/{repository}"
DEFAULT_BRANCH_QUERY = ".default_branch"
MISSING_LOOK_REASON = (
    "This pull request changes files people see ({changed_files}), and its 'Proof in"
    " practice' section shows no picture. Render the change, open the screenshot with the"
    " Read tool and check it against the ask, then put the screenshot in the section as an"
    " image link, before and after when the change alters an existing view. Where the session"
    " cannot upload an image, publish the screenshots as an Artifact page and link it. The person who"
    " asked sees the same proof you looked at. Read " + PROOF_GUIDE_PATH + " for the full rule."
)
CHANGED_FILES_SEPARATOR = ", "
UNREADABLE_CHANGES_REASON = (
    "Neither git in this directory nor the GitHub compare API can list the files this"
    " pull request changes, so the picture check cannot tell whether people see the change."
    " Name the repository and head branch with --repo and --head, run the create call"
    " from a checkout of the head branch with origin fetched, or put a screenshot or"
    " Artifact link in the 'Proof in practice' section and run the create call again."
    " Take one of these routes now, before any change to this gate. Read "
    + PROOF_GUIDE_PATH
    + " for the full rule."
)
FEATURE_TITLE_PATTERN = r"^\s*feat(\([^)]*\))?!?:"
EVAL_HEADING_PATTERN = r"^(#{1,6})[ \t]+evals?[ \t]*#*[ \t]*$"
EVAL_GUIDE_PATH = "~/.claude/docs/rule-guides/features-start-with-an-eval.md"
MISSING_EVAL_SECTION_REASON = (
    "This feature pull request has no 'Eval' section naming its eval. A feature that"
    " changes what agents read or load is built against an eval: input cases with their"
    " expected results, a runner, and a grader. Run it before the change and after it."
    " Then add an 'Eval' heading to the body that names the eval's cases and grader,"
    " gives the command that runs it in backticks, and quotes its result. Read "
    + EVAL_GUIDE_PATH
    + " for the full rule."
)
ALL_PROOF_GATE_DENY_MARKERS = (PROOF_GUIDE_PATH, EXISTING_WORK_GUIDE_PATH, EVAL_GUIDE_PATH)
ALL_PROOF_GATE_FILE_NAMES = frozenset(
    {
        "pull_request_proof.py",
        "pull_request_proof_constants.py",
        "evidence_tier.py",
        "evidence_tier_constants.py",
        "pull_request_proof_edit_gate.py",
        "pre_tool_use_dispatcher_constants.py",
    }
)
GATE_EDIT_BEFORE_ROUTE_REASON = (
    "The pull request proof gate denied a create call in this session, and its deny"
    " named the way through. Take that route now. Add what the deny asked for, such as"
    " a screenshot or Artifact link in the 'Proof in practice' section, then run the"
    " create call again. The deny text is the instruction. Edit this gate only"
    " after a create call passes it. Read " + PROOF_GUIDE_PATH + " for the full rule."
)
WINDOWS_PATH_SEPARATOR = "\\"
POSIX_PATH_SEPARATOR = "/"
WHAT_THIS_DOES_HEADING_PATTERN = r"^(#{1,6})[ \t]+what this does[ \t]*#*[ \t]*$"
MISSING_FLOWCHART_REASON = (
    "This pull request body has no flowchart under its 'What this does' heading. Draw"
    " the flow before the change and after it as a fenced mermaid block whose first line"
    " starts with 'flowchart' and that holds at least two nodes joined by an arrow."
    " Keep the chart under 'What this does', put plain sentences around it, and draw a"
    " short chart for a one-step change."
)
