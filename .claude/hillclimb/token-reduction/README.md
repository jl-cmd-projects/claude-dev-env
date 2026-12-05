# Token reduction results

This folder holds the measurement base for the token reduction work: raw usage
records, the trial manifest, and the scripts that turn them into `results.md`.

## Add a trial and rebuild the table

Run every command from this folder.

1. Create the trial's folder, then reduce its transcript to usage records:

   ```
   mkdir -p usage_records/<harness>/<arm>/<task_id>
   python extract_usage.py <transcript.jsonl> --output usage_records/<harness>/<arm>/<task_id>/<trial_id>.jsonl
   ```

   The input is a Claude Code transcript or a
   `claude -p --output-format stream-json --verbose` stream. The extractor
   writes one record per API request and copies token counts and the model
   name only.

2. Add one row to `trials.jsonl` with these keys: `harness`, `arm`, `task_id`,
   `trial_id`, `model`, `reasoning_effort` (a string or `null`), `outcome`
   (`"pass"`, `"fail"` or `null`), `output_tokens_final` (`true` or `false`),
   and `usage_records`. The `usage_records` value is the path from step 1.
   Names use letters, digits, `.`, `_` and `-`.

3. Rebuild and verify:

   ```
   python build_table.py --write
   python build_table.py --check
   ```

`build_table.py --check` exits 0 when `results.md` matches the records, exits 1
with a diff when it differs, and exits 2 when an input is invalid.

## Records in this folder

Both rows come from one Claude Code cloud session on
2026-12-05, read from its transcript event stream. They prove the pipeline end
to end. Each row observes one session segment with no task outcome, and
the two rows support no comparison.

- `observed-pre-clear`: the 16 requests before the session ran `/clear`.
- `observed-post-clear`: the 15 requests after it.

Checks run on the captured counts:

- In each segment, every request's `cache_read_input_tokens` equals the prior
  request's cache read plus cache write.
- The last request's context length is 178,544, the `used_tokens` figure the
  session record reports.

Known limit: the event stream stores the first streaming snapshot of each
response, so `output_tokens` in these two files undercounts. The session record
reports 20,305 generated tokens and these files sum to 937. Input, cache write
and cache read counts are unaffected. Both manifest rows set
`output_tokens_final` to `false`, and the table marks their output cells
`(partial)`. A trial whose records carry the final usage block of each response
sets it to `true`.
