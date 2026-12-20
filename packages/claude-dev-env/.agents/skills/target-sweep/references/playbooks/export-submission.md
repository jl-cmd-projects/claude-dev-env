# Export & submission

Make every export, package, upload, publish, and portal submission flow fast, idempotent, guarded at boundaries, and verified by readback against a local fake or staging target. Follow [`../inverse-trust-pyramid.md`](../inverse-trust-pyramid.md) for the pyramid layers, performance mantras, benchmark checklist, and comment hygiene.

## Use when

- `python-automation` Seller Portal and CDP flows: `CDP Automations/` (`theme_exports/`, `new_theme_submission/`, `cert_failure_processor/`, `review_email_processor/`, `os_update_workflow/`, `portal_recapture/`, `mock_portal/`), `CDP Automations/discount_automation/` (`src/plan/`, `src/set/`, `src/results/`, `src/core/portal_session.py`, `config/portal_discount_rules.yaml`), `shared_utils/web_automation/samsung_portal/`.
- `python-automation` packaging, delivery, and upload clients: `YouTube Uploads/`, `stp_version_promoter/`, `shared_utils/files/drive_staged_upload.py`, `shared_utils/files/drive_production_backup.py`, `shared_utils/imagegen/broker_client.py`, `shared_utils/imagegen/handoff_drive.py`, `shared_utils/theme_assets/editor_upload_contract.py`, `shared_utils/theme_assets/preview_capture_client.py`.
- `claude-dev-env` release, publish, and PR-upload helpers: `packages/claude-dev-env/bin/` (including `publish-directory-pointer.mjs`), `packages/claude-dev-env/scripts/gh_artifact_upload.py`, `packages/claude-dev-env/scripts/local_report_publisher.py`, `packages/claude-dev-env/scripts/verify_installable_package.py`, `.github/workflows/publish.yml`.
- Any task or diff matching `export`, `submit`/`submission`, `portal`, `cdp`, `seller`, `discount`, `youtube`, `upload`, `publish`, `delivery`, `promote`/`promoter`, or `api-client`.

## Baseline & P95 target

Freeze one repeatable harness against `CDP Automations/mock_portal/`, a local fake API, or a dry-run staging package before editing. Record:

- **Latency:** per-item and full-batch export/submit **P50** and **P95** across worst-case batch size and payload bytes.
- **Traffic:** total API/CDP calls per run, retry/backoff count, and remaining rate-limit header headroom (`x-ratelimit-remaining` / `Retry-After` floor).
- **Correctness:** identical exported/submitted items, verified readback state, and **error rate = 0**.
- **Named limiter:** classify the bottleneck before optimizing — **remote rate limit**, **sequential REST round-trips**, or **local serialization/packaging** (archive compression, transcoding, JSON/XML generation).

Set a concrete P95 and call-count target that relieves the named limiter without shrinking rate-limit headroom or weakening idempotency.

## Consolidate & cut

Delegate deletion and simplification to `cleanup` first, backing up only at the first failing gate:

- Replace sequential REST N+1 calls with batched GraphQL queries or bulk endpoints; run independent read-only fetches in bounded parallel pools inside rate-limit headroom.
- Eliminate duplicate upload, packaging, retry, and preflight validation scripts; route every caller through one sanctioned client and schema contract per integration.
- Cache read-only lookups (auth metadata, catalog IDs, portal rules, remote asset lists) for the run; invalidate on write.
- Keep every mutating write idempotent with durable journal or receipt dedupe (`CDP Automations/discount_automation/src/set/journal.py`, timestamped immutable asset names in `gh_artifact_upload.py`, atomic writes in `stp_version_promoter/atomic_write.py`).
- Skip packaging or uploading no-op items when the local content hash and remote receipt already match.

## Structural guards

Encode every recurring rule as an automated lint, static test, or boundary check that fails closed:

- **Boundary schema validation:** parse and validate every payload, manifest, YAML/CSV rule file, and package layout before the first network write or portal submit.
- **Safe URL & protocol allowlists:** reject unexpected schemes (`file:`, `javascript:`, unapproved `http:`), cross-host redirects, and unpinned upload destinations at the client boundary.
- **Paginated list reads:** fail any REST or GraphQL list call that omits `per_page=100` or `--paginate` (or cursor exhaustion) instead of trusting page 1.
- **Zero secret & path leaks:** block secrets, bearer tokens, private keys/PEMs, session cookies, and local home paths in logs, payloads, error dumps, and published artifacts.
- **Dry-run & mock-portal default:** enforce `shared_utils/web_automation/testing/network_guard.py` and `shared_utils/web_automation/config/live_portal_access.py` so tests default to dry-run or `mock_portal` and block live portal traffic without explicit opt-in.
- **Explicit App/login role boundaries:** bind automated writes to the dedicated App token or service identity (such as `actions/create-github-app-token` in `.github/workflows/publish.yml`), failing closed if a personal login or wrong account is active.

## Testing net

Prove pure invariants with property tests and transport behavior with real readback:

- **Property tests (`hypothesis` / `fast-check`):**
  - Pagination merging: duplicate page boundaries, empty final page, shuffled cursor chunks, and exact item-count preservation.
  - Idempotent retry state machines: partial failures, timeout-after-commit, repeated replays, and journal restarts converge to one remote state with zero duplicates.
  - Payload escaping: Unicode, quotes, newlines, XML/JSON control characters, and sanitized filenames round-trip without corruption or injection.
  - URL validation: disallowed schemes/hosts, query/fragment injection, percent-encoding tricks, and path traversal fail closed.
- **True E2E tests:** run the real CLI, workflow script, or submission flow against `CDP Automations/mock_portal/`, a local fake API, or a dry-run staging package (for example local tarball packing via `verify_installable_package.py`). Assert the **readback** matches what was submitted, never just an HTTP `200` or mock call count.

## Verify & handoff

1. Re-run the frozen P95 harness and compare before vs after (latency, call count, retries, headroom, `errors = 0`).
2. Update the matching verification doc with any new guard, oracle, or portal rule:
   - `CDP Automations/.claude/skills/run-portal-automation/` (portal flows and live-access guard)
   - `.claude/skills/verify/discounts.md` (discount plan, set journal, results, and portal lookup states)
   - `.claude/skills/verifying-production-ledgers/` (durable ledger and receipt verification)
   - `.agents/skills/verify/features/release-publish.md` (npm publish, release PR, and version-chain checks)
3. Run `deslop` and `no-comments` on the changed files before committing.
4. Finish with `suggest` naming the single highest-impact follow-up.

## Pitfalls

- **Silently truncated page-1 REST lists:** REST endpoints default to 30 items per page. Omitting `per_page=100` or `--paginate` drops older items and tricks reconcile logic into duplicate creates.
- **Non-idempotent retries:** retrying a timed-out POST or form submit without a journal, idempotency key, or readback check duplicates live submissions, discounts, or release assets.
- **Personal login instead of App token:** running automated merges, reviews, or publishes under a personal login breaks workflow triggers, muddies audit trails, and crosses role boundaries.
- **Credentials in debug traces:** logging request headers, env dicts, `curl -v` output, or raw form state leaks bearer tokens, PEMs, session cookies, and home paths into CI logs or durable artifacts.
