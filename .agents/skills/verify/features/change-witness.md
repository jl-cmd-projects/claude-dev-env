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

Add `--json` to emit the full structured `WitnessReport`. Pass `--max-generated <N>` to bound synthesized inputs per callable and `--seed <N>` to control deterministic input synthesis.

## Recorded inputs and custom probes

- Corpus files, base-branch tests, and `.pr-witness.json` load from the base checkout (`--base`) so head edits cannot alter probes or expectations.
- Place recorded input fixtures in `.pr-witness/corpus/*.json` or `*.jsonl` (`{"symbol": "...", "args": [...], "kwargs": {...}}` or `{"target": "path/to/file.py::func", ...}`).
- The witness also extracts literal call arguments from base-branch tests (`test_*.py`, `*_test.py`) using direct `from <module> import <symbol>` imports and `ast.Name` calls.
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

- `0`: `SAFE` — changed production targets executed side by side with zero unmatched behavior changes, zero visual diffs, zero unobservable gaps, and (for bugfix requests) at least one matched fix.
- `1`: `BROKEN` — head syntax or encoding error, corrupt or escaping image path, timeout, unrequested crash, or refactor behavior/visual regression, with the first failing input and before/after outcome printed.
- `2`: `ERROR` — git ref, worktree, I/O, encoding, or argument error.
- `3`: `QUESTION` — vague request with changed behavior, bugfix with zero observed behavior changes, unrequested side effect, visual diff needing before/after confirmation, base syntax error, or unobservable changed path.

## Tests

```bash
python3 -m pytest packages/claude-dev-env/scripts/tests/test_pr_verification_witness.py -v
```
