# Windows Filesystem Safety

Full text behind [`rules/windows-filesystem-safe.md`](../../rules/windows-filesystem-safe.md), which loads in sessions as the short form.

Never call `shutil.rmtree` with `ignore_errors=True` — Windows `ReadOnly` files (e.g. `.git/objects/pack/`) raise `PermissionError`, the flag swallows it, and the tree silently stays on disk. Use an `onexc` (Python >= 3.12) / `onerror` handler that runs `os.chmod(target_path, stat.S_IWRITE)` then retries the removal function the failure interrupted.

In Node, call `mkdirSync(targetPath, { recursive: true })` when the directory may already exist.

The staged policy lint's `rmtree-safety` rule checks Python files. It reports the unsafe rmtree pattern and returns the full `force_rmtree` safe-pattern code. CI runs that lint against the merge base.

Define the safe handler trio (`_strip_read_only_and_retry`, `_force_remove_tree` / `force_rmtree`, and the `inspect.signature` onexc/onerror guard) once in a shared Windows-filesystem utility module, and import it from every call site. A second local copy drifts from the first, so a fix lands in one and the other keeps the bug (CODE_RULES.md, CORE PRINCIPLES, "Reuse before create"). The same `rmtree-safety` lint rule reports a local re-definition of any trio member outside the shared home and points the writer at the import. This complements the same-directory `check_duplicate_function_body_across_files` check, which a copy between two distant packages slips past.

## Clean a tree in PowerShell

Check these steps in review.

1. Use absolute paths and pass them with `-LiteralPath`. Verify that the target is strictly inside the owned root. Keep other processes from changing the tree during cleanup.
2. Check each path component before opening the next one. Inspect the full target tree one directory level at a time, including hidden entries. If any entry has the `ReparsePoint` attribute, such as a junction or symbolic link, stop before changing attributes or deleting anything.
3. For each checked item that has `ReadOnly`, clear only that attribute. Preserve its other attributes.
4. Remove checked files and then empty directories, working from the leaves to the target. Check that the target is gone. Report any path that could not be verified or removed.
