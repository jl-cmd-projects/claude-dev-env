---
name: fetch-large-file
description: Fetch a file from Google Drive or another cloud store into this environment when the connector's download tool refuses it for size (Drive refuses files over 10 MB). Checks the hosts, downloads over HTTPS, checks size and md5 against the connector's metadata, and prints the revoke step. Use before you tell the user a file is out of reach, or offer their computer, a token, or a new file host.
---

# Fetch a large file

A file too large for the connector's download tool is still in reach. The user gives one setting once and one yes, and everything else stays in this environment. Do not send the work to the user's computer, ask for a token, build a service, or host the files somewhere new.

## Run it

Read each file's id, name, size, and md5 from the connector's metadata (`get_file_metadata` on Drive gives `md5Checksum`), then run the command with one `--file` per file and a destination folder outside any repository:

```bash
python "${CLAUDE_SKILL_DIR}/scripts/fetch_large_file.py" --destination <work folder> --file <id> <name> <size> <md5>
```

Then follow [reference/steps.md](reference/steps.md): the step for each exit code, the one ask, and the revoke check.

## Layout

| File | What it holds |
|---|---|
| `scripts/fetch_large_file.py` | The probe, the download, the checks, and the revoke lines |
| `scripts/fetch_large_file_constants/config/constants.py` | The Drive address and hosts, exit codes, and printed lines |
| `reference/steps.md` | The step for each exit code, the one ask to the user, and the revoke check |
| `scripts/test_fetch_large_file.py` | Runs the command against a local file store and a local proxy that refuses hosts |
