# UI & dashboards

Apply [../shared-rules.md](../shared-rules.md) and [../inverse-trust-pyramid.md](../inverse-trust-pyramid.md).

## Use when

- `claude-dev-env`: `.agents/skills/{agent-hub,agent-status-page,agent-status-watchdog,work-board}/**`, HTML/CSS views.
- Companion repo: `tools/theme_batch_page/**`, `tools/nightly_findings_dashboard/**`, `theme_sounds/**` review pages.
- Prompts naming a dashboard, status page, hub, review/batch page, panel, drawer, or browser UI.

## Baseline & P95 target

- HTTP keep-alive: 5-round alternating run (`median`, range, P95, P99/max, `errors === 0`, equal bytes).
- Browser load: 5-round headless Chromium `DOMContentLoaded` and `load` P95.
- Update commit: 100-row live update P95 under `16.6 ms` (one 60 Hz frame).
- Layout & color: `scrollWidth <= innerWidth` at `390x844` + desktop; light/dark WCAG AA and neutral grey audit.
- Limiter: separate fresh TCP/loopback connect and external font/network waits from JS/DOM work.

## Consolidate & cut

- Split into pure `core/`, I/O/cache `ingest/`, browser `ui/`, and static `guards/`.
- Merge duplicate HTML shells, repeated CSS, and overlapping daemons/watchers into one owner.
- Drop blocking font `<link>` tags and CSS `@import`; use system or local non-blocking assets.
- Move `deriveRows`/filters/sorts to `ingest/`; build each response once per data change.
- Answer unchanged requests with `304`.
- Replace `innerHTML` list rebuilds with keyed DOM patching on one `requestAnimationFrame` scheduler in `ui/`.

## Structural guards

- Layer bans: forbid `core/` and `ui/` from importing `fs`, `http`, `child_process` (`node:*`), or `ingest/`.
- Blocking assets: zero external font `<link>` tags or CSS `@import` rules.
- Ad-hoc timers: zero `setTimeout`, `setInterval`, or `requestIdleCallback` in `ui/`.
- Sync server I/O: zero `readFileSync`, `statSync`, `readdirSync`, `existsSync` in `createServer(...)` handlers.
- Unsafe surgery: zero regex edits on `<style>`/HTML strings, `new Function()`, or `eval()`.
- Colors: ban default hex/names (`blue`, `red`, `green`, `purple`, `#0000ee`, `#551a8b`) and hex outside `:root`.
- Greys & contrast: fail `S < 16%` with `L` in `28..74`, and any light/dark pair below `4.5:1`.
- Excuse comments: fail hack/workaround/TODO-perf/FIXME/XXX comments statically.

## Testing & verify

- Property tests: reducers, filters, sorts, ID/URL sanitization, contrast/grey math, and negative `guards/` fixtures.
- Playwright E2E: interactive controls, SSE updates, reload persistence, zero console/page errors.
- Screenshots: desktop + `390x844` in light/dark mode; inspect figure-ground clarity, clipping, and focus states.
- Record guard, E2E, and screenshot paths in the matching verify map.

## Pitfalls

- Windows `fetch` adds ~`15.6 ms` connect jitter; use `http.Agent({ keepAlive: true })` and `performance.now()`.
- Warm beige cards can pass `4.5:1` contrast yet flatten figure-ground; inspect rendered PNGs too.
- Open SSE streams or `fs.watch` hang `server.close()`; bind server, SSE, and watchers to one `AbortController`.
- Single DOM waits skip queued `rAF` paints; await a double `requestAnimationFrame` for the 100-row budget.
