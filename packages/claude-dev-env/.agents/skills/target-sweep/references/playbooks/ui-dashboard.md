# UI & dashboards

Make every dashboard, review page, and HTML snapshot fast, crisp, structurally guarded, and proven in a headless browser using [../inverse-trust-pyramid.md](../inverse-trust-pyramid.md).

## Use when

- `claude-dev-env`: `.agents/skills/agent-hub/**`, `.agents/skills/agent-status-page/**`, `.agents/skills/agent-status-watchdog/**`, `.agents/skills/work-board/**`, and any `*.html`, `*.css`, or client `*.js`/`*.mjs` view.
- companion automation repo: `tools/theme_batch_page/**`, `tools/nightly_findings_dashboard/**`, `theme_sounds/**` review pages, `shepherd_dashboard` views, and generated HTML snapshots.
- Any request naming a dashboard, status page, hub, review page, batch page, panel, drawer, or browser UI.

## Baseline & P95 target

Freeze one repeatable harness before editing code and record:

- **HTTP keep-alive:** 5-round alternating keep-alive run reporting median, range, P95, and P99/max with `errors === 0` and identical response bytes.
- **Browser load:** 5-round headless Chromium `DOMContentLoaded` and `load` P95 against the live local server or snapshot file.
- **Update commit:** 100-row live update commit P95 under `16.6 ms` (one 60 Hz frame budget).
- **Phone layout:** horizontal overflow check (`scrollWidth <= innerWidth`) at `390x844` plus desktop width.
- **Color audit:** light and dark theme WCAG AA contrast check and neutral grey saturation audit across every token and rendered pair.
- **Named limiters:** separate fresh loopback/TCP connect overhead from keep-alive HTTP, and isolate external font or network waits before blaming JS or DOM code.

## Consolidate & cut

Delegate the first pass to `cleanup` and apply the cheapest-first order from [../inverse-trust-pyramid.md](../inverse-trust-pyramid.md):

- Split the target into four clean folders: pure `core/`, I/O and caching `ingest/`, browser render `ui/`, and static `guards/`.
- Merge duplicate HTML shells, repeated CSS rules, and overlapping background daemons or file watchers into one owner.
- Drop blocking Google Fonts `<link>` tags and CSS `@import` rules; switch to system font stacks or local non-blocking assets.
- Move `deriveRows`, filter indexes, sort helpers, and row transforms out of request and render hot paths into `ingest/`.
- Cache pre-serialized UTF-8 response buffers and strong `ETag`s keyed by `mtime`/`size` or content hash; reply `304 Not Modified` on match.
- Replace full-list `innerHTML` rebuilds with keyed DOM row patching scheduled on one `requestAnimationFrame` scheduler in `ui/`.

## Structural guards

Wire automated checks under `guards/` into the repo test command so violations fail immediately:

- **Layer import bans:** forbid `core/` and `ui/` from importing `fs`, `node:fs`, `http`, `node:http`, `child_process`, `node:child_process`, or `ingest/`.
- **Blocking assets:** allow zero external font `<link>` tags and zero CSS `@import` rules.
- **Ad-hoc timers:** allow zero `setTimeout`, `setInterval`, or `requestIdleCallback` calls inside `ui/`; route updates through the single `requestAnimationFrame` scheduler.
- **Sync server I/O:** allow zero sync I/O (`readFileSync`, `statSync`, `readdirSync`, `existsSync`) inside `createServer(...)` handlers.
- **Unsafe surgery:** allow zero regex edits against `<style>` blocks or HTML strings, and zero `new Function()` or `eval()` calls.
- **Hack comments:** allow zero `// hack`, `// workaround`, or `// TODO perf` excuses; fix the structure or add an owned, expiring allowlist entry in `guards/`.
- **Color literals:** ban default framework hex and named colors (such as `blue`, `red`, `green`, `purple`, `#0000ff`, `#ff0000`, `#008000`) and raw hex literals outside `:root` tokens.
- **Muddy greys:** fail any neutral token matching `S < 16% && L` in `28..74`.
- **Contrast and links:** fail any foreground/background pair below WCAG AA `< 4.5:1` in light or dark mode, and ban default link blue (`#0000ee` / `#551a8b`).

## Testing net

- **Property tests (`fast-check`):** test pure state reducers, filters, sorts, ID/URL sanitization, palette contrast/grey math, and every `guards/` rule (including negative fixtures proving each guard rejects malformed input). Use `hypothesis` for Python-side snapshot builders.
- **Playwright end-to-end tests:** boot the local server (or open the built snapshot) and exercise every interactive control (search, filters, sorts, tabs, drawers, theme toggle), live SSE updates, and full page reload persistence with zero console or page errors.
- **Phone viewport & screenshots:** verify zero horizontal overflow at `390x844`, capture desktop and `390x844` screenshots in light and dark mode, and inspect the rendered PNGs for figure-ground clarity, clipping, and focus states.

## Verify & handoff

- Re-run the exact frozen 5-round harness, record before vs after P95, 100-row commit time, errors, and bytes, and revert any change that stays within noise.
- Update the target's verify surface (`VERIFY.md` or the repo's matching `verify` playbook) with the guard command, Playwright E2E command, and screenshot locations.
- Run `deslop` and `no-comments` across the diff before commit.
- Finish with `suggest` naming the single highest-impact follow-up.

## Pitfalls

- **Windows `fetch` 15.6 ms loopback noise:** Windows timer granularity adds ~`15.6 ms` jitter to fresh loopback `fetch` connects. Measure with HTTP keep-alive (`http.Agent({ keepAlive: true })`) and `performance.now()` before chasing false regressions.
- **Warm beige collapsing figure-ground despite AA math:** Off-white beige cards and muted warm borders can satisfy `4.5:1` text contrast yet blend into one flat sheet. Always inspect light and dark screenshots alongside ratio checks.
- **`server.close()` hanging on SSE or `fs.watch`:** Live event streams and open watchers keep Node alive so tests pass assertions and then hang on exit. Tie every server, SSE response, and watcher to one `AbortController` and abort plus close them in teardown.
- **`rAF` paint timing in Playwright:** Waiting only on a DOM mutation skips the queued `requestAnimationFrame` commit, and fixed sleeps hide slow frames. Await a double `requestAnimationFrame` (or a performance commit mark) inside `page.evaluate` when timing the 100-row update budget.
