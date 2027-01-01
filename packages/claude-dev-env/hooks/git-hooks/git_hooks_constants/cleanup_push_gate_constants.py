"""Constants for the global two-tier cleanup push gate."""

from __future__ import annotations

import re

SCHEMA_VERSION: int = 1
TARGETED_THRESHOLD_LINES: int = 100
FULL_THRESHOLD_LINES: int = 200
MAX_ANCESTOR_COMMITS: int = 50
JSON_INDENT_SPACES: int = 2
DOT_SLASH_PREFIX_LEN: int = 2
MINIMUM_BRANCH_REF_FIELDS: int = 2
DIFF_PLUS_HEADER_PREFIX_LEN: int = 4
DIFF_QUOTED_B_PREFIX_LEN: int = 3

MODE_TARGETED: str = "targeted-mode"
MODE_FULL: str = "full-mode"
LANE_SPEED_FOCUSED: str = "speed-focused"
LANE_CLEANUP_FOCUSED: str = "cleanup-focused"
ALL_TARGETED_REQUIRED_LANES: frozenset[str] = frozenset({LANE_SPEED_FOCUSED})
ALL_FULL_REQUIRED_LANES: frozenset[str] = frozenset({LANE_SPEED_FOCUSED, LANE_CLEANUP_FOCUSED})

ALL_DEFAULT_RECORD_SUBPATH: tuple[str, ...] = (".claude", "cleanup-full-mode")
CLOUD_CI_SESSION_ENV_VAR: str = "CLOUD_CI_SESSION"
CLOUD_CI_SESSION_SKIP_VALUE: str = "1"
ALL_SKIP_REF_PREFIXES: tuple[str, ...] = (
    "refs/heads/claude/cloud-ci-",
    "refs/heads/claude/cleanup-record/",
)
HEX_SHA_PATTERN: re.Pattern[str] = re.compile(r"^[0-9a-fA-F]{7,64}$")
REPOSITORY_SLUG_PATTERN: re.Pattern[str] = re.compile(r"(?:^|[/@])github\.com[/:](?P<slug>[\w.-]+/[\w.-]+?)(?:\.git)?/?$")
TREE_SHA_PATTERN: re.Pattern[str] = re.compile(r"^[0-9a-fA-F]{40,64}$")

GIT_TIMEOUT_SECONDS: int = 15
ALL_LOCAL_FALLBACK_BASE_BRANCHES: tuple[str, ...] = ("main", "master")
ALL_GIT_VERIFY_PREFIX: tuple[str, ...] = ("rev-parse", "--verify", "--quiet")
ALL_GIT_DIFF_PREFIX: tuple[str, ...] = ("-c", "core.quotepath=false", "diff", "--unified=0", "--no-color", "--no-ext-diff", "-M")
ALL_GIT_UPSTREAM_QUERY: tuple[str, ...] = ("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}")
ALL_GIT_CURRENT_BRANCH_QUERY: tuple[str, ...] = ("rev-parse", "--abbrev-ref", "HEAD")
ALL_GIT_LOCAL_BRANCHES_QUERY: tuple[str, ...] = ("for-each-ref", "--format=%(refname) %(objectname)", "refs/heads/")
SUBCOMMAND_CHECK: str = "check"
SUBCOMMAND_WRITE_RECORD: str = "write-record"
ALL_COMMON_CLI_FLAGS: tuple[str, ...] = ("--repo", "--remote", "--base", "--commit", "--record-dir", "--git-dir", "--work-tree")
ALL_DIFF_SKIP_HEADER_PREFIXES: tuple[str, ...] = (
    "index ", "--- ", "@@ ", "new file ", "deleted file ", "rename ", "+<<<<<<< ", "+=======", "+>>>>>>> "
)

ALL_GENERATED_BASENAMES: frozenset[str] = frozenset(
    {
        "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lockb", "bun.lock",
        "poetry.lock", "uv.lock", "cargo.lock", "composer.lock", "gemfile.lock",
        "go.sum", "pipfile.lock", "flake.lock", "mix.lock", "podfile.lock",
        "shrinkwrap.yaml", "npm-shrinkwrap.json", "coverage.xml", "lcov.info",
    }
)
ALL_GENERATED_SUFFIXES: tuple[str, ...] = (
    ".min.js", ".min.mjs", ".min.cjs", ".min.css", ".map", ".lock", ".snap",
    ".pb.go", ".pb.py", "_pb2.py", "_pb2_grpc.py", ".g.dart", ".freezed.dart",
    ".generated.ts", ".generated.js", ".generated.py", ".generated.cs", ".designer.cs",
)
ALL_GENERATED_PATH_SEGMENTS: frozenset[str] = frozenset(
    {"node_modules", "__generated__", "vendor", "dist", ".next"}
)

ALL_HASH_COMMENT_SUFFIXES: frozenset[str] = frozenset(
    {
        ".py", ".sh", ".bash", ".zsh", ".yml", ".yaml", ".toml", ".rb", ".pl",
        ".r", ".ps1", ".psm1", ".psd1", ".tf", ".hcl", ".ini", ".cfg", ".conf", ".mk",
    }
)
ALL_HASH_COMMENT_BASENAMES: frozenset[str] = frozenset(
    {"makefile", "dockerfile", ".gitignore", ".gitattributes", ".env"}
)
ALL_SLASH_COMMENT_SUFFIXES: frozenset[str] = frozenset(
    {
        ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".go", ".rs", ".java", ".kt",
        ".kts", ".c", ".h", ".cc", ".cpp", ".hpp", ".cs", ".swift", ".scala",
        ".jsonc", ".css", ".scss", ".sass", ".less", ".proto", ".zig", ".dart",
    }
)
ALL_DASH_COMMENT_SUFFIXES: frozenset[str] = frozenset({".sql", ".lua", ".hs", ".elm"})
ALL_HTML_COMMENT_SUFFIXES: frozenset[str] = frozenset({".html", ".htm", ".xml", ".svg", ".md", ".mdx"})
