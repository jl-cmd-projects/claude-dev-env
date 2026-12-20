# Export & submission

Apply [../shared-rules.md](../shared-rules.md) and [../inverse-trust-pyramid.md](../inverse-trust-pyramid.md).

## Use when

| Companion portal/CDP | `CDP Automations/{theme_exports,new_theme_submission,cert_failure_processor,review_email_processor,os_update_workflow,portal_recapture,mock_portal,discount_automation}/` |
| Companion delivery | `YouTube Uploads/`, `stp_version_promoter/`, `shared_utils/files/{drive_staged_upload,drive_production_backup}.py`, `shared_utils/imagegen/{broker_client,handoff_drive}.py`, `shared_utils/theme_assets/{editor_upload_contract,preview_capture_client}.py` |
| `claude-dev-env` | `packages/claude-dev-env/bin/publish-directory-pointer.mjs`, `packages/claude-dev-env/scripts/{gh_artifact_upload,local_report_publisher,verify_installable_package}.py`, `.github/workflows/publish.yml` |
| Triggers | export, submit, portal, CDP, seller, discount, YouTube, upload, publish, delivery, promote, API client |

## Baseline & P95 target

- Harness: `CDP Automations/mock_portal/`, local fake API, or dry-run staging package.
- Latency & traffic: per-item/batch P50 and P95, API/CDP calls, retries, `x-ratelimit-remaining` / `Retry-After` floor.
- Correctness: identical items, verified readback state, `errors === 0`.
- Limiter: remote rate limit, sequential REST round-trips, or local packaging/serialization.

## Consolidate & cut

- Replace REST N+1 loops with batched GraphQL/bulk endpoints; bound parallel read-only fetches within headroom.
- Route callers through one sanctioned client and schema contract per integration.
- Cache run-scoped read-only lookups (auth metadata, catalog IDs, portal rules, remote lists); invalidate on write.
- Dedupe writes via journals/immutable names (`CDP Automations/discount_automation/src/set/journal.py`, `gh_artifact_upload.py`, `stp_version_promoter/atomic_write.py`).
- Skip no-op packaging/uploads when local hash and remote receipt match.

## Structural guards

- Validate payloads, manifests, YAML/CSV rules, and package layouts before first network write.
- Enforce URL/protocol allowlists; reject `file:`, `javascript:`, unapproved `http:`, and cross-host redirects.
- Fail REST/GraphQL list reads missing `per_page=100`, `--paginate`, or cursor exhaustion.
- Block secrets, bearer tokens, PEMs, cookies, and local home paths in logs, payloads, and artifacts.
- Default dry-run/mock via `network_guard.py` and `live_portal_access.py` under `shared_utils/web_automation/`.
- Require App tokens (`actions/create-github-app-token` in `publish.yml`); fail on personal login.

## Testing & verify

- Property tests: pagination merging, idempotent retry/journal state machines, payload escaping, URL rejection.
- E2E: run CLI/flow against `mock_portal/`, fake API, or `verify_installable_package.py`; check readback.
- Verify docs: `run-portal-automation/`, `discounts`, `verifying-production-ledgers/`, `release-publish.md`.

## Pitfalls

- Omitting `per_page=100` or `--paginate` truncates REST lists at 30 items and causes duplicate creates.
- Retrying a timed-out POST/submit without a journal, idempotency key, or readback duplicates live state.
- Running writes under a personal login breaks workflow triggers and audit trails; require an App token.
- Debug dumps (`curl -v`, headers, env dicts) leak tokens, PEMs, cookies, and home paths.
