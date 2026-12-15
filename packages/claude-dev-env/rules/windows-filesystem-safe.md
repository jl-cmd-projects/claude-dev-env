---
paths:
  - "**/*.py"
  - "**/*.mjs"
  - "**/*.js"
  - "**/*.ts"
  - "**/*.ps1"
---

# Windows Filesystem Safety

**When:** Removing a directory tree or creating a directory in Python or Node, or cleaning a directory tree in PowerShell.

Call `shutil.rmtree` with an `onexc` (Python 3.12 and later) or `onerror` handler that runs `os.chmod(target_path, stat.S_IWRITE)` and retries. `ignore_errors=True` leaves read-only trees on disk. In Node, call `mkdirSync(targetPath, { recursive: true })` on a path that may exist. Import the shared `force_rmtree` handler trio from its one shared Windows-filesystem module.

In PowerShell, verify the absolute target stays inside the owned root. Stop before changing anything if a path crosses a reparse point. Clear only the `ReadOnly` attribute on checked items that need it.

**Enforcement:** the staged policy lint's `rmtree-safety` rule checks Python and returns the full `force_rmtree` code. CI runs it against the merge base. Check the PowerShell steps in review.

**Full text:** [guide](../docs/rule-guides/windows-filesystem-safe.md).
