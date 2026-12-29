# Change witness

Run old and new pull request code side by side on recorded and generated inputs, list each behavior that changed, match it to the request, and emit one verdict: `SAFE` (exit 0), `BROKEN` (exit 1) with the failing input, or `QUESTION` (exit 3) with one clear question and before/after evidence.

Merging remains with the owner until the sealed evaluation check meets the catch and false-pass thresholds.

## Command

Run from the repository root:

```bash
python3 packages/claude-dev-env/scripts/change_witness.py \
  --repo . \
  --base origin/main \
  --head HEAD \
  --request "<pull request title and body>" \
  --artifacts-dir /tmp/witness-artifacts
```

Add `--json` to emit the full structured `WitnessReport`.

## Recorded inputs and custom probes

- Place recorded input fixtures in `.pr-witness/corpus/*.json` or `*.jsonl` (`{"symbol": "...", "args": [...], "kwargs": {...}}`).
- The witness also extracts literal call arguments from base-branch tests (`test_*.py`, `*_test.py`) so pre-existing contracts run unchanged against both sides.
- Declare repository-specific differential commands in `.pr-witness.json`:

```json
{
  "probes": [
    {
      "name": "theme-preview",
      "command": ["python3", "scripts/render_preview.py"],
      "path_prefixes": ["themes/"],
      "output_images": ["artifacts/preview.png"]
    }
  ]
}
```

## Exit codes

- `0`: `SAFE` — every changed target executed side by side with zero unmatched behavior changes, zero visual diffs, and zero unobservable gaps.
- `1`: `BROKEN` — syntax error, timeout, unrequested crash, or refactor behavior regression, with the minimal failing input and before/after outcome printed.
- `2`: `ERROR` — git ref or worktree setup error.
- `3`: `QUESTION` — vague request with changed behavior, unrequested side effect, visual diff needing before/after confirmation, or unobservable changed file.

## Tests

```bash
python3 -m pytest packages/claude-dev-env/scripts/tests/test_pr_verification_witness.py -v
```
