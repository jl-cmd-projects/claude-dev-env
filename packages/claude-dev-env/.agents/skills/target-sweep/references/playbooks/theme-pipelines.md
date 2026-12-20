# Theme & media pipelines

Consolidate, guard, speed up, and verify Samsung theme, icon, Dialer, sound, and STP pipelines end to end.

Follow [../inverse-trust-pyramid.md](../inverse-trust-pyramid.md) for layer order, performance mantras, the P95 benchmark checklist, and comment hygiene; do not restate those rules here.

## Use when

- Changes touch `python-automation` pipeline packages or launchers:
  - `New Theme Automation/` (`01_prep.bat`, `02_convert.bat`, `run_prep.py`, `run.py`, `src/`).
  - `build_theme_icons/` (icon master generation, compositing, `export_ship_size.py`, `normalize_layers.py`, `pixel_firewall.py`).
  - `theme_dialer_pipeline/` (`cli_commands.py`, `pipeline/`, Dialer PSD composition and publication).
  - `theme_sounds/` (`ace_step/`, `sound_scripts/make_theme_sounds.py`, `master_r3.py`, `check_sounds.py`, `place_theme_sounds.py`).
  - `stp_static_wallpaper_strip/` (`python -m stp_static_wallpaper_strip <path-to.stp> [--execute] [--summary-json <path>]`).
  - `stp_version_promoter/` (`atomic_write.py`, `per_theme_loop.py`, `clock_font_resize.py`).
  - `cert_fix_queue/` (`run_cli.py`, `pipeline/`, `scripts/run_cert_fix_queue_daily_summary_task.cmd`).
- Changes touch shared media helpers in `shared_utils/theme_assets/` or `shared_utils/files/`, or offline Studio tools in `CDP Automations/portal_recapture/` (`offline_studio_preview.py`, `nine_patch_editor_check.py`).
- Nearby `claude-dev-env` wrappers (no runtime pipeline code lives here): `.agents/skills/windows-scheduled-task` (headless Task Scheduler jobs), `.agents/skills/fetch-large-file` (downloading >10 MB cloud theme archives with MD5 checks), `.agents/skills/build-eval` (tracks `verify-design-icon-pipeline/evals/run_evals.py` in `evals/review/baseline.md`), and `.agents/skills/codex-cleanse` (session cleanup, distinct from `python-automation`'s `.claude/skills/verify-codex-generated-images-cleanse`).

## Baseline & P95 target

Freeze one repeatable harness on realistic theme folders and STP fixtures before editing:

| Metric | Measure | Notes |
| --- | --- | --- |
| Stage wall time | Per-theme and batch P50, P95, and max | Record Prep, Convert, icons, Dialer, sounds, strip, promote, and cert-fix separately. |
| Subprocess count | Total spawns per theme and per batch | Count `ffmpeg`, `ffprobe`, `ace-step`, Chrome, and Python child invocations. |
| Temp disk bytes | Peak bytes written outside final STP | Track extraction trees (`Art/Assets/Extracted`), `.tmp` archives, and audio intermediates. |
| Output integrity | Valid ZIP/STP, member diffs, asset counts | Require zero corrupt archives, zero dropped `.9.png` markers, and matching receipts. |
| Named limiter | CPU decode, disk, subprocess, or network | Isolate `Y:` share latency, Chrome startup, ACE-Step lock waits, and image decode before tuning. |

Set explicit P95 and peak-temp budgets from the frozen baseline before keeping any optimization.

## Consolidate & cut

- Delegate deletion and simplification to `cleanup`; remove dead scripts, redundant staging copies, and obsolete format fallbacks before tuning loops.
- Eliminate duplicate image, ZIP, and audio passes: reuse decoded PIL/OpenCV images, inspect archive members in one `ZipFile` open, and reuse cached sound captions/clips (`.theme-sound-captions/captions-<digest>.json`, `.theme-sounds/clips/`) when inputs match.
- Reuse warm processes instead of spawning per asset: batch `ffmpeg`/`ffprobe` or Python work and keep ACE-Step serialized through `<ACE-Step folder>/.ace-step-turn.lock` rather than relaunching per clip.
- Batch I/O against network shares (`Y:`), keep source archives read-only, and stream passthrough entries (`shared_utils/theme_assets/stp_archive.py`) into sibling `.tmp` files before atomic `os.replace` (`stp_version_promoter/atomic_write.py`).
- Bound parallel workers to measured host CPU, RAM, and share headroom (`verify_parallel_convert.py drive --workers N`); never spawn unbounded pools.

## Structural guards

Extend `.semgrep/` (alongside `child_process_without_time_limit.yml`, `raw_subprocess_timeout_outside_process_tree.yml`, `silent_except_exception.yml`, `duplicate_file_read_in_function.yml`) and CI tests so these fail closed:

- **Unvalidated 9-patch members:** reject any `.9.png` write bypassing `shared_utils.theme_assets.nine_patch_validity` (`checked_member_bytes` / CLI) and `portal_recapture.nine_patch_editor_check`.
- **Unguarded overwrites of delivered STPs:** require pre-overwrite Drive backup (`shared_utils/files/drive_production_backup.py`), `Fixed STPs/<AccountFolder>/` invariant checks (`cert_fix_queue/docs/load-bearing-invariant.md`), and atomic sibling `.tmp` swap.
- **Hardcoded local user paths:** block `C:\Users\...`, personal drive letters, and machine-specific Python binaries outside documented launcher configs (flag cases like hardcoded `C:\Python313\python.exe` in `.cmd` wrappers).
- **Unbounded worker pools:** require explicit validated `--workers` caps and BLAS thread caps (`New Theme Automation/run.py`) on `ThreadPoolExecutor` / `ProcessPoolExecutor`.
- **Swallowed non-zero exits:** fail any `subprocess` or `.bat`/`.cmd` wrapper that ignores `returncode`/`%errorlevel%` or silently converts errors into empty output or exit `0`.
- **Duplicate asset-resize helpers:** route resize logic through `shared_utils/theme_assets/` (`imaging.py`, `transparent_contain_fit.py`, `dynamic_resize.py`) instead of adding new ad-hoc `Image.resize` / `cv2.resize` wrappers across `build_theme_icons/`, `theme_dialer_pipeline/`, and `stp_version_promoter/`.

## Testing net

- **Property tests (`hypothesis`):** assert invariants across generated inputs — output pixel dimensions and aspect ratios, alpha/channel preservation and color bounds, deterministic slot/member naming, and idempotent rerun convergence (second run yields identical member bytes and manifest digests).
- **True E2E on golden STP fixtures:** run public CLIs (`run.py`, `run_prep.py`, `stp_static_wallpaper_strip`, `stp_version_promoter`, `cert_fix_queue`) against isolated fixture copies, never mocked internal helpers only.
- **Offline visual proof:** capture real rendered screens with `CDP Automations/` `python -m portal_recapture.offline_studio_preview --stp <theme.stp> --output <dir> --screen <NN>` and assert `outcome: "captured"` in each JSON receipt.
- **Dual 9-patch parity:** confirm offline validator and headless Chrome editor oracle exit `0` and agree on every `.9.` entry.

## Verify & handoff

1. Route every changed path through `python-automation`'s `.claude/skills/verify/SKILL.md`:
   - Prep: `.claude/skills/verify-theme-prep/SKILL.md` (`verify_theme_prep.py doctor`).
   - Convert: `.claude/skills/verify/convert.md` (`verify_theme_conversion.py doctor`, `verify_parallel_convert.py`).
   - Offline Studio: `.claude/skills/verify-theme-studio/SKILL.md`.
   - Icons & 9-patch: `.claude/skills/verify-design-icon-pipeline/SKILL.md` and `.claude/skills/verify/references/nine-patch-validity.md`.
   - Dialer: `.claude/skills/verify-design-dialer-pipeline/SKILL.md` (`verify_published_dialer.py`).
   - Sounds: `.claude/skills/verify/theme-sounds.md` (`bash .claude/hooks/theme_sounds_environment.sh check`).
   - Cert fixes: `.claude/skills/verify-cert-fixes/SKILL.md` (`verify_cert_fixes.py doctor`).
2. Save proof logs outside `Art/Assets/Extracted` (e.g., `.audit/<run-id>/`) and report each oracle verdict and exit code on its own line.
3. Run `deslop` and `no-comments` on changed files before commit, re-run the frozen P95 harness, and finish with `suggest` naming the single highest-impact follow-up.

## Pitfalls

- **Using the online editor for verification:** only production export touches the online Themes Studio; always verify and capture previews offline via `offline_studio_preview`.
- **Windows `cmd.exe` path and quoting splits:** spaces in `New Theme Automation` or `Theme Editor Themes`, unquoted `%~dp0`/`%1`, and mismatched quotes break `.bat`/`.cmd` launchers; pass list args directly via Python `subprocess` with `shell=False` and preserve `%errorlevel%`.
- **Partial non-atomic STP writes:** writing directly to a target `.stp` on a cached SMB share (`Y:`) leaves truncated archives after crashes or disconnects; stream to a sibling `.tmp`, validate before swap, and retry `os.replace` until the share shows the target.
- **Image resize stripping alpha or 9-patch borders:** naive `Image.resize` or mode conversion drops RGBA transparency or blurs/destroys 1-pixel `#000000` stretch markers on `.9.png` edges; preserve RGBA, crop/rebuild 9-patch borders outside the stretch payload, and re-run both 9-patch validators.
