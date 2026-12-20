from __future__ import annotations

import importlib.util
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check_pr_description.py"
_SPEC = importlib.util.spec_from_file_location("check_pr_description", _SCRIPT)
assert _SPEC and _SPEC.loader
_MODULE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MODULE)
check_pr_description = _MODULE.check_pr_description

VALID_BODY = """## What this does

Adds a check for pull request descriptions.

```mermaid
flowchart TD
  A[Pull request] --> B[Check runs]
```

<details><summary>Full detail</summary>

## What changed

- Added description format check.

## Existing work

- None.

## Proof in practice

- Ran pytest.

## Risk

- Low risk.

## How to revert

- Revert this pull request.

</details>

## Request

Add a CI check for pull request descriptions.
"""


def test_accepts_valid_description() -> None:
    assert check_pr_description(VALID_BODY) == []


def test_rejects_missing_marker() -> None:
    body = VALID_BODY.replace("## Risk\n", "")
    errors = check_pr_description(body)
    assert errors == ["Missing required marker: ## Risk"]


def test_rejects_out_of_order_marker() -> None:
    body = VALID_BODY.replace(
        "## Risk\n\n- Low risk.\n\n## How to revert\n\n- Revert this pull request.",
        "## How to revert\n\n- Revert this pull request.\n\n## Risk\n\n- Low risk.",
    )
    errors = check_pr_description(body)
    assert errors == ["Marker out of order: ## How to revert"]
