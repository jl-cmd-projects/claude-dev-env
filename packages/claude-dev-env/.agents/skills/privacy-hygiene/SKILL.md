---
name: privacy-hygiene
description: Check a repository for secrets and personal data before publishing.
disable-model-invocation: true
---

Run the [full sweep](reference/sweep-procedure.md) before public PRs or pushing logs, screenshots, configs, support transcripts or machine paths, and after scanner findings. Check commit messages and durable posts separately. CI scans every added commit, including tests. Keep intentional public identities documented.

NAS exceptions come from `CLAUDE_NAS_HOST` or `~/.claude/local-identity.json`. Never rewrite history without explicit approval. Removing leaked values does not rotate credentials.
