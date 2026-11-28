# Vendored libraries

The hooks run on any Python 3.11 or later with no install step, so the libraries they import live here, copied unchanged from their PyPI wheels.

| Package | Version | Source | License |
|---|---|---|---|
| `markdown_it` | markdown-it-py 4.3.0 | https://pypi.org/project/markdown-it-py/4.3.0/ | MIT, `markdown_it/LICENSE` |
| `mdurl` | mdurl 0.1.2 | https://pypi.org/project/mdurl/0.1.2/ | MIT, `mdurl/LICENSE` |

`hooks/blocking/pull_request_proof.py` reads pull request bodies with `markdown_it`, which needs `mdurl`. The policy lint, ruff and mypy skip this folder, because the code is upstream code. Each `<package>-<version>.RECORD` file is the wheel's own file list with SHA-256 digests, and `test_vendored_reader_files_should_match_their_wheel_records` in `hooks/blocking/test_pull_request_proof.py` fails when a file here differs from its record or a Python file has no record. To update a package, replace its folder and its RECORD file with the files from the new wheel and change its row.
