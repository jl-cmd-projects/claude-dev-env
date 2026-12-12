"""Behavior tests for the pure PII scanner."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path
from re import Match
from types import FrameType

import pytest

_HOOK_DIR = Path(__file__).parent
_HOOKS_DIR = _HOOK_DIR.parent
_POLICY_TESTS_DIR = _HOOKS_DIR.parent / "scripts" / "tests"
if str(_HOOK_DIR) not in sys.path:
    sys.path.insert(0, str(_HOOK_DIR))
if str(_HOOKS_DIR) not in sys.path:
    sys.path.insert(0, str(_HOOKS_DIR))
if str(_POLICY_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_POLICY_TESTS_DIR))

from pii_scanner import (  # noqa: E402
    is_path_exempt_from_pii_scan,
    scan_text_for_pii,
)
from repository_policy_test_support import initialize_repository, run_git, run_policy

from blocking import pii_scanner as policy_scanner

SYNTHETIC_GITHUB_TOKEN = "ghp_" + ("A" * 36)
SYNTHETIC_AWS_KEY = "AKIA" + ("B" * 16)
SYNTHETIC_PEM_HEADER = "-----BEGIN RSA PRIVATE KEY-----"
SYNTHETIC_REAL_EMAIL = "person.fixture@company-example.io"
SYNTHETIC_SAFE_EMAIL = "user@example.com"
SYNTHETIC_GITHUB_NOREPLY_EMAIL = "81234567+octocat@users.noreply.github.com"
SYNTHETIC_HOME_PATH = r"C:\Users\fixture_real_user\notes.txt"
SYNTHETIC_PLACEHOLDER_HOME = r"C:\Users\<you>\notes.txt"
SYNTHETIC_PRIVATE_IP = "192.168.42.17"
SYNTHETIC_PUBLIC_IP = "8.8.8.8"
NAS_HOST_ENVIRONMENT_VARIABLE = "CLAUDE_NAS_HOST"
SYNTHETIC_NAS_PRIVATE_IP = "10.20.30.40"
SYNTHETIC_NAS_HOSTNAME = "nas.example.local"
SYNTHETIC_NAS_SSH_COMMAND = f"ssh -p 2200 operator@{SYNTHETIC_NAS_PRIVATE_IP} uptime"


def test_flags_real_email_and_allows_example_domain() -> None:
    all_email_hits = scan_text_for_pii(f"contact {SYNTHETIC_REAL_EMAIL}")
    all_safe_hits = scan_text_for_pii(f"contact {SYNTHETIC_SAFE_EMAIL}")
    assert any(each.category == "email" for each in all_email_hits)
    assert all_email_hits[0].matched_text == SYNTHETIC_REAL_EMAIL
    assert all_safe_hits == []


def test_allows_github_noreply_email_and_still_flags_a_company_lookalike() -> None:
    all_noreply_hits = scan_text_for_pii(f"commit author {SYNTHETIC_GITHUB_NOREPLY_EMAIL}")
    all_lookalike_hits = scan_text_for_pii("contact person@users.noreply.github.com.evil.io")
    assert all_noreply_hits == []
    assert any(each.category == "email" for each in all_lookalike_hits)


def test_flags_home_path_and_allows_placeholder_user() -> None:
    all_home_hits = scan_text_for_pii(f"path is {SYNTHETIC_HOME_PATH}")
    all_placeholder_hits = scan_text_for_pii(f"path is {SYNTHETIC_PLACEHOLDER_HOME}")
    assert any(each.category == "home-path" for each in all_home_hits)
    assert all_placeholder_hits == []


def test_allows_hygiene_placeholder_username_example() -> None:
    assert scan_text_for_pii(r"path is C:\Users\example\notes.txt") == []
    assert scan_text_for_pii("path is C:/Users/example/.claude/hooks") == []


def test_flags_unix_home_path() -> None:
    all_unix_hits = scan_text_for_pii("config lives in /Users/fixture_real_user/.config")
    assert any(each.category == "home-path" for each in all_unix_hits)


def test_flags_raw_escaped_windows_home_path() -> None:
    all_home_hits = scan_text_for_pii(r"path is C:\\Users\\concrete-user\\file")
    assert [each.matched_text for each in all_home_hits] == [r"C:\\Users\\concrete-user"]


def test_flags_unc_windows_home_path_at_each_share_depth() -> None:
    all_home_hits = scan_text_for_pii(
        r"path is \\server\Users\concrete-user\file"
        "\n"
        r"path is \\server name\My Share\Users\other-user\file"
    )
    assert [each.matched_text for each in all_home_hits] == [
        r"\\server\Users\concrete-user",
        r"\\server name\My Share\Users\other-user",
    ]


def test_flags_forward_slash_unc_home_paths() -> None:
    all_home_hits = scan_text_for_pii(
        "path is //server/Users/concrete-user/file\npath is //server/share/Users/other-user/file"
    )
    assert [each.matched_text for each in all_home_hits] == [
        "//server/Users/concrete-user",
        "//server/share/Users/other-user",
    ]


def test_allows_http_urls_with_users_segments() -> None:
    all_home_hits = scan_text_for_pii(
        "https://docs-7.example.com/Users/concrete-user/file"
    ) + scan_text_for_pii("http://server-2/share/Users/concrete-user/file")
    assert all_home_hits == []


def test_allows_http_urls_with_home_segments() -> None:
    assert scan_text_for_pii("https://home/user/file") == []
    assert scan_text_for_pii("https://Users/user/file") == []
    assert scan_text_for_pii("https://[::1]/home/user/file") == []
    assert scan_text_for_pii("https://[2001:db8::1]/Users/user/file") == []
    assert scan_text_for_pii("https://docs-7.example.com/home/concrete-user/file") == []


def test_flags_absolute_and_file_uri_home_paths() -> None:
    all_home_hits = scan_text_for_pii("path is /home/concrete-user/file")
    all_home_hits += scan_text_for_pii("path is file:///home/concrete-user/file")
    all_home_hits += scan_text_for_pii("path is file://server/home/concrete-user/file")
    all_home_hits += scan_text_for_pii("path is FILE://server/home/other-user/file")
    all_home_hits += scan_text_for_pii("path is FILE://server/share/home/third-user/file")
    assert [each.matched_text for each in all_home_hits] == [
        "/home/concrete-user",
        "file:///home/concrete-user",
        "file://server/home/concrete-user",
        "FILE://server/home/other-user",
        "FILE://server/share/home/third-user",
    ]


def test_flags_file_uri_home_path() -> None:
    all_home_hits = scan_text_for_pii(
        "path is file:///Users/concrete-user/file"
        "\n"
        "path is file://server/Users/concrete-user/file"
        "\n"
        "path is FILE:///Users/other-user/file"
        "\n"
        "path is FILE://server/share/Users/third-user/file"
    )
    assert [each.matched_text for each in all_home_hits] == [
        "file:///Users/concrete-user",
        "file://server/Users/concrete-user",
        "FILE:///Users/other-user",
        "FILE://server/share/Users/third-user",
    ]


def test_flags_private_ip_and_allows_public_ip() -> None:
    all_lan_hits = scan_text_for_pii(f"host {SYNTHETIC_PRIVATE_IP}")
    all_dns_hits = scan_text_for_pii(f"dns {SYNTHETIC_PUBLIC_IP}")
    assert any(each.category == "private-ip" for each in all_lan_hits)
    assert all_lan_hits[0].matched_text == SYNTHETIC_PRIVATE_IP
    assert all_dns_hits == []


def test_allows_loopback_unspecified_and_link_local_addresses() -> None:
    assert scan_text_for_pii("http://127.0.0.1:8080/health") == []
    assert scan_text_for_pii("Listen on 0.0.0.0:8000") == []
    assert scan_text_for_pii("peer 169.254.10.20") == []


def test_allows_the_nas_host_resolved_from_local_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(NAS_HOST_ENVIRONMENT_VARIABLE, SYNTHETIC_NAS_PRIVATE_IP)
    assert scan_text_for_pii(SYNTHETIC_NAS_SSH_COMMAND) == []


def test_flags_private_ip_that_is_not_the_configured_nas_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(NAS_HOST_ENVIRONMENT_VARIABLE, SYNTHETIC_NAS_PRIVATE_IP)
    all_lan_hits = scan_text_for_pii(f"peer {SYNTHETIC_PRIVATE_IP}")
    assert [each.matched_text for each in all_lan_hits] == [SYNTHETIC_PRIVATE_IP]


def test_should_keep_first_seen_address_order_when_the_allowed_host_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    peer = "172.16.0.8"
    text = f"{SYNTHETIC_PRIVATE_IP} {SYNTHETIC_NAS_PRIVATE_IP} {peer} {SYNTHETIC_PRIVATE_IP}"
    monkeypatch.setenv(NAS_HOST_ENVIRONMENT_VARIABLE, SYNTHETIC_NAS_PRIVATE_IP)
    all_first_hits = scan_text_for_pii(text)
    assert [each_hit.matched_text for each_hit in all_first_hits] == [SYNTHETIC_PRIVATE_IP, peer]

    monkeypatch.setenv(NAS_HOST_ENVIRONMENT_VARIABLE, SYNTHETIC_PRIVATE_IP)
    all_next_hits = scan_text_for_pii(text)
    assert [each_hit.matched_text for each_hit in all_next_hits] == [SYNTHETIC_NAS_PRIVATE_IP, peer]


def test_flags_private_ip_when_the_configured_nas_host_is_a_hostname(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(NAS_HOST_ENVIRONMENT_VARIABLE, SYNTHETIC_NAS_HOSTNAME)
    all_lan_hits = scan_text_for_pii(f"host {SYNTHETIC_PRIVATE_IP}")
    assert any(each.category == "private-ip" for each in all_lan_hits)


def test_flags_github_token_aws_key_and_pem_header() -> None:
    all_github_hits = scan_text_for_pii(f"export TOKEN={SYNTHETIC_GITHUB_TOKEN}")
    all_aws_hits = scan_text_for_pii(f"key={SYNTHETIC_AWS_KEY}")
    all_pem_hits = scan_text_for_pii(SYNTHETIC_PEM_HEADER + "\nabc\n")
    assert any(each.category == "secret" for each in all_github_hits)
    assert any(each.category == "secret" for each in all_aws_hits)
    assert any(each.category == "secret" for each in all_pem_hits)


def test_secret_and_email_previews_are_redacted() -> None:
    all_secret_hits = scan_text_for_pii(f"export TOKEN={SYNTHETIC_GITHUB_TOKEN}")
    all_email_hits = scan_text_for_pii(f"contact {SYNTHETIC_REAL_EMAIL}")
    secret_finding = next(each for each in all_secret_hits if each.category == "secret")
    email_finding = next(each for each in all_email_hits if each.category == "email")
    assert secret_finding.matched_text == SYNTHETIC_GITHUB_TOKEN
    assert SYNTHETIC_GITHUB_TOKEN not in secret_finding.preview
    assert "…" in secret_finding.preview
    assert email_finding.matched_text == SYNTHETIC_REAL_EMAIL
    assert SYNTHETIC_REAL_EMAIL not in email_finding.preview
    assert "…" in email_finding.preview


def test_allows_common_cloud_and_system_home_usernames() -> None:
    assert scan_text_for_pii(r"C:\Users\ubuntu\notes.txt") == []
    assert scan_text_for_pii(r"C:\Users\admin\notes.txt") == []
    assert scan_text_for_pii("/home/runner/work/repo") == []
    assert scan_text_for_pii("/home/container/app") == []


def test_flags_genuine_human_home_username() -> None:
    all_human_hits = scan_text_for_pii(r"C:\Users\johnsmith\notes.txt")
    assert any(each.category == "home-path" for each in all_human_hits)


def test_short_nonsafe_email_preview_is_fully_redacted() -> None:
    all_email_hits = scan_text_for_pii("reach owner@acme.io")
    email_finding = next(each for each in all_email_hits if each.category == "email")
    assert email_finding.matched_text == "owner@acme.io"
    assert email_finding.preview == "[redacted]"
    assert "owner" not in email_finding.preview


def test_home_path_preview_redacts_only_the_username() -> None:
    all_home_hits = scan_text_for_pii(r"path is C:\Users\johnsmith\secret.txt")
    home_finding = next(each for each in all_home_hits if each.category == "home-path")
    assert "johnsmith" not in home_finding.preview
    assert "[redacted]" in home_finding.preview
    assert "Users" in home_finding.preview


def test_home_path_preview_redacts_home_segment_when_name_repeats_earlier() -> None:
    all_home_hits = scan_text_for_pii(r"path is C:\Users\Users\secret.txt")
    home_finding = next(each for each in all_home_hits if each.category == "home-path")
    assert home_finding.preview == r"C:\Users\[redacted]"


def test_clean_prose_returns_no_findings() -> None:
    prose = "Ship the fix. Use user@example.com in docs. Path is C:/Users/<you>/."
    assert scan_text_for_pii(prose) == []


def test_path_exemptions_for_tests_license_and_self_modules() -> None:
    assert is_path_exempt_from_pii_scan("packages/hooks/blocking/test_pii_scanner.py")
    assert is_path_exempt_from_pii_scan("LICENSE")
    assert is_path_exempt_from_pii_scan("LICENSE.md")
    assert is_path_exempt_from_pii_scan("hooks/blocking/pii_scanner.py")
    assert is_path_exempt_from_pii_scan(
        "packages/claude-dev-env/hooks/hooks_constants/pii_prevention_constants.py"
    )
    assert not is_path_exempt_from_pii_scan("vendor/pii_scanner.py")
    assert not is_path_exempt_from_pii_scan("not_hooks/blocking/pii_scanner.py")
    assert not is_path_exempt_from_pii_scan("xhooks/blocking/pii_scanner.py")
    assert not is_path_exempt_from_pii_scan("LICENSE_leak.env")
    assert not is_path_exempt_from_pii_scan("src/app/settings.md")
    assert not is_path_exempt_from_pii_scan("test_notes.md")
    assert not is_path_exempt_from_pii_scan("test_secrets.env")
    assert not is_path_exempt_from_pii_scan("")


def test_empty_path_still_scans_payload_text() -> None:
    all_hits = scan_text_for_pii(f"contact {SYNTHETIC_REAL_EMAIL}")
    assert any(each.category == "email" for each in all_hits)


def test_home_match_stops_at_source_string_boundary() -> None:
    findings = scan_text_for_pii('path = "C:/Users/concrete-user"\nnext_path = "C:/data"')
    assert [(item.category, item.matched_text) for item in findings] == [
        ("home-path", "C:/Users/concrete-user")
    ]


def test_should_find_home_paths_on_each_line_of_a_many_line_text() -> None:
    findings = scan_text_for_pii(
        "first C:/Users/concrete-user\r\nplain line\n/home/second-user/notes\n"
        "last \\\\server\\share\\Users\\third-user"
    )
    assert [item.matched_text for item in findings] == [
        "C:/Users/concrete-user",
        "/home/second-user",
        "\\\\server\\share\\Users\\third-user",
    ]


def test_should_keep_whole_text_end_rules_for_an_excluded_name_that_ends_a_line() -> None:
    findings = scan_text_for_pii("C:/Users/Public\nhello\n/Users/Shared\n\nend\nC:/Users/Public")
    assert [item.matched_text for item in findings] == ["C:/Users/Public", "/Users/Shared"]


def test_should_find_a_home_path_that_ends_a_line_without_a_trailing_newline() -> None:
    findings = scan_text_for_pii("plain line\nfile:///home/fourth-user")
    assert [item.matched_text for item in findings] == ["file:///home/fourth-user"]


def test_allows_interpolated_home_username() -> None:
    assert scan_text_for_pii('path = f"C:/Users/{username}/Documents"') == []
    assert scan_text_for_pii('path = f"C:/Users/{username}"\nnext_path = "C:/data"') == []


def test_template_username_does_not_exempt_literal_username() -> None:
    findings = scan_text_for_pii('path = "C:/Users/concrete-user{suffix}/Documents"')
    assert [item.category for item in findings] == ["home-path"]


def test_preserves_apostrophes_and_parentheses_in_usernames() -> None:
    findings = scan_text_for_pii("C:/Users/O'Neil/Documents\nC:/Users/Jane (Work)/Documents")
    assert [item.matched_text for item in findings] == ["C:/Users/O'Neil", "C:/Users/Jane (Work)"]


def test_escaped_placeholder_username_uses_complete_separator() -> None:
    assert scan_text_for_pii(r"C:\\Users\\example\\Documents") == []


def test_repository_policy_e2e_should_limit_searches_and_keep_redacted_findings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(NAS_HOST_ENVIRONMENT_VARIABLE, SYNTHETIC_NAS_PRIVATE_IP)
    initialize_repository(tmp_path)
    plain_files = 24
    for each_number in range(plain_files):
        (tmp_path / f"guide-{each_number}.txt").write_text(
            "Users can find the home link throughout docs/index.md.\n" * 20, encoding="utf-8"
        )
    (tmp_path / "decorators.txt").write_text(
        "@fixture\n" * 1000 + "\u754c/" * 65536, encoding="utf-8"
    )
    contacts = tmp_path / "contacts.txt"
    contacts.write_text(SYNTHETIC_SAFE_EMAIL, encoding="utf-8")
    notes = tmp_path / "notes.txt"
    notes.write_text(
        f"{SYNTHETIC_SAFE_EMAIL} {SYNTHETIC_NAS_PRIVATE_IP} 8.10.11.12.13\n"
        f"/home/runner/work {SYNTHETIC_AWS_KEY[:-1]} ghp_short github_pat_short\n",
        encoding="utf-8",
    )
    run_git(tmp_path, ("add", "-A"))
    assert run_policy(tmp_path) == (0, "", "")
    contacts.write_text("a@b.co\n" * 96 + "contact@acme.net", encoding="utf-8")
    dense_prefix = ("@.\n" * 1000).ljust(4096 - len("\nC:/"), "\u754c")
    notes.write_text(
        f"{dense_prefix}\nC:/U\u017ferS\\fixture-user/docs\n"
        f"{SYNTHETIC_PEM_HEADER}\n{SYNTHETIC_AWS_KEY}\n{SYNTHETIC_GITHUB_TOKEN}\n"
        f"github_pat_{'C' * 20}\n"
        "8.10.11.12.13 10.11.12.13\nowner@acme.io",
        encoding="utf-8",
    )
    searches = 0

    def count_search(frame: FrameType, event: str, operation: object) -> None:
        nonlocal searches
        if event != "c_call" or frame.f_globals.get("__name__") != "blocking.pii_scanner":
            return
        if getattr(operation, "__name__", "") == "finditer":
            searches += 1
        elif getattr(operation, "__name__", "") == "casefold":
            fold_length = len(getattr(operation, "__self__", ""))
            assert fold_length <= 65536

    previous_profile = sys.getprofile()
    try:
        sys.setprofile(count_search)
        exit_code, report, errors = run_policy(tmp_path)
    finally:
        sys.setprofile(previous_profile)
    assert exit_code == 1
    assert errors == ""
    assert report.splitlines() == [
        "tracked-secrets: contacts.txt: [email] [redacted]",
        "tracked-secrets: contacts.txt: [email] cont\u2026.net",
    ] + [
        f"tracked-secrets: notes.txt: {each_finding}"
        for each_finding in (
            "[email] [redacted]",
            "[home-path] C:/U\u017ferS\\[redacted]",
            "[private-ip] 10.11.12.13",
            "[secret] ----\u2026----",
            "[secret] AKIA\u2026BBBB",
            "[secret] ghp_\u2026AAAA",
            "[secret] gith\u2026CCCC",
        )
    ]
    assert 0 < searches <= 7 * (plain_files + 3) // 10


def test_repository_policy_e2e_should_bound_email_search_in_a_sparse_guide(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    initialize_repository(tmp_path)
    step = "Check the release notes before publishing the guide.\n"
    guide = step * 512 + "Contact owner@acme.io for review.\n" + step * 64
    (tmp_path / "guide.txt").write_text(guide, encoding="utf-8")
    run_git(tmp_path, ("add", "-A"))
    pattern = policy_scanner.EMAIL_PATTERN

    class MeteredEmailPattern:
        characters = 0

        def finditer(
            self, string: str, pos: int = 0, endpos: int = sys.maxsize
        ) -> Iterator[Match[str]]:
            self.characters += min(len(string), endpos) - pos
            return pattern.finditer(string, pos, endpos)

    meter = MeteredEmailPattern()
    monkeypatch.setattr(policy_scanner, "EMAIL_PATTERN", meter)
    assert run_policy(tmp_path) == (1, "tracked-secrets: guide.txt: [email] [redacted]\n", "")
    assert 0 < meter.characters <= len(guide) // 10
