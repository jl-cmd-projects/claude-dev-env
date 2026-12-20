# Theme & media pipelines

Apply [../shared-rules.md](../shared-rules.md) and [../inverse-trust-pyramid.md](../inverse-trust-pyramid.md).

## Use when

| Surface | Key paths & commands |
| --- | --- |
| Prep / Convert | `New Theme Automation/` (`01_prep.bat`, `02_convert.bat`, `run_prep.py`, `run.py`, `src/`) |
| Icons / Dialer | `build_theme_icons/` (`export_ship_size.py`, `normalize_layers.py`, `pixel_firewall.py`), `theme_dialer_pipeline/` (`cli_commands.py`, `pipeline/`) |
| Sounds | `theme_sounds/` (`ace_step/`, `sound_scripts/{make_theme_sounds,master_r3,check_sounds,place_theme_sounds}.py`) |
| Strip / Promote | `stp_static_wallpaper_strip/` (`python -m stp_static_wallpaper_strip <path-to.stp> [--execute] [--summary-json <path>]`), `stp_version_promoter/` (`atomic_write.py`, `per_theme_loop.py`, `clock_font_resize.py`) |
| Cert / Studio | `cert_fix_queue/` (`run_cli.py`, `pipeline/`, `scripts/run_cert_fix_queue_daily_summary_task.cmd`), `CDP Automations/portal_recapture/` (`offline_studio_preview.py`, `nine_patch_editor_check.py`) |
| Helpers / Wrappers | `shared_utils/{theme_assets,files}/`, `windows-scheduled-task`, `fetch-large-file`, `build-eval` (`verify-design-icon-pipeline/evals/run_evals.py`), `codex-cleanse` |

## Baseline & P95 target

| Metric | Measure | Notes |
| --- | --- | --- |
| Stage wall time | Per-theme & batch P50/P95/max | Prep, Convert, icons, Dialer, sounds, strip, promote, cert-fix |
| Subprocess count | Spawns per theme & batch | `ffmpeg`, `ffprobe`, `ace-step`, Chrome, Python |
| Temp disk bytes | Peak outside final STP | `Art/Assets/Extracted`, `.tmp` archives, audio intermediates |
| Integrity | ZIP/STP validity & counts | Zero corrupt archives or dropped `.9.png` markers |
| Named limiter | Dominant bottleneck | `Y:` share latency, Chrome start, ACE-Step lock, decode |

## Consolidate & cut

- Reuse decoded PIL/OpenCV images, inspect each archive in one `ZipFile` open, and reuse cached sound artifacts.
- Sound caches: `.theme-sound-captions/captions-<digest>.json` and `.theme-sounds/clips/`.
- Serialize ACE-Step via `<ACE-Step folder>/.ace-step-turn.lock`; batch `ffmpeg`/`ffprobe` work.
- Stream via `stp_archive.py` to sibling `.tmp` before `os.replace` (`stp_version_promoter/atomic_write.py`).
- Cap workers (`verify_parallel_convert.py drive --workers N`) and BLAS threads (`New Theme Automation/run.py`).

## Structural guards (`.semgrep/` + CI)

- `.semgrep/`: `child_process_without_time_limit.yml`, `raw_subprocess_timeout_outside_process_tree.yml`.
- Semgrep (quality): `silent_except_exception.yml`, `duplicate_file_read_in_function.yml`.
- 9-patch: enforce `nine_patch_validity.py` (`checked_member_bytes`) and `nine_patch_editor_check`.
- Overwrites: require `drive_production_backup.py`, `Fixed STPs/<AccountFolder>/` invariant, and atomic swap.
- Paths: block hardcoded homes, drive letters, and binaries (e.g., `C:\Python313\python.exe` in `.cmd`).
- Exits & resize: fail ignored `%errorlevel%`; use `shared_utils/theme_assets/` (`imaging`, `dynamic_resize`).

## Testing & verify

- Property tests: output dimensions/aspect, alpha bounds, slot naming, and idempotent rerun digests.
- E2E: golden STPs; `offline_studio_preview --stp <theme.stp> --output <dir> --screen <NN>` (`outcome: "captured"`).
- Verify: `verify-theme-prep`, `verify` convert (`verify_theme_conversion.py doctor`), `verify-theme-studio`.
- Icons/Dialer/Sounds: `verify-design-icon-pipeline`, `verify_published_dialer.py`, `theme_sounds_environment.sh check`.
- Cert fixes: `verify-cert-fixes` (`verify_cert_fixes.py doctor`).
- Store logs outside `Art/Assets/Extracted` (e.g., `.audit/<run-id>/`) with each oracle exit code on one line.

## Pitfalls

- Only production export uses the online editor; verify offline via `offline_studio_preview`.
- Spaces in Windows paths break `.bat`/`.cmd` quoting; pass argv lists with `shell=False` and keep `%errorlevel%`.
- Direct `.stp` writes on `Y:` leave truncated archives; validate sibling `.tmp` and retry `os.replace`.
- Naive `Image.resize` strips RGBA or blurs 1-px `#000000` `.9.png` markers; preserve borders and re-validate.
