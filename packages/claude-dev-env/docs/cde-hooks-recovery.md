# Hook Daemon Recovery Guide

Use this runbook when `cde-hooks` stalls, blocks an expected command, stops forwarding GitHub requests, or drops hook entries across Claude Code, Codex, Cursor, or Antigravity.

## Where everything lives

| Item | Windows | macOS / Linux |
| --- | --- | --- |
| Binary | `%USERPROFILE%\.claude\hooks\cde-hooks.exe` | `~/.claude/hooks/cde-hooks` |
| State and endpoint file | `%LOCALAPPDATA%\cde-hooks\endpoint.json` | `$XDG_RUNTIME_DIR/cde-hooks/endpoint.json` (else `~/.claude/state/cde-hooks/endpoint.json`) |
| Startup lock file | `%LOCALAPPDATA%\cde-hooks\serve.lock` | `<state dir>/serve.lock` |
| GitHub proxy token file | `%USERPROFILE%\.config\cde-hooks\github-token` | `~/.config/cde-hooks/github-token` (or `CDE_GH_TOKEN_FILE`, `/opt/antigravity/tokens/github/access_token`, `CDE_GH_VAULT_FILE`) |
| Claude Code config | `%USERPROFILE%\.claude\settings.json` | `~/.claude/settings.json` |
| Codex config | `%USERPROFILE%\.codex\hooks.json` | `~/.codex/hooks.json` |
| Cursor config | `%USERPROFILE%\.cursor\hooks.json` | `~/.cursor/hooks.json` |
| Antigravity config | `%USERPROFILE%\.gemini\config\hooks.json` | `~/.gemini/config/hooks.json` |
| Policy source | `packages/claude-dev-env/go/internal/policy/` | `packages/claude-dev-env/go/internal/policy/` |
| Proxy source | `packages/claude-dev-env/go/internal/ghbroker/` | `packages/claude-dev-env/go/internal/ghbroker/` |
| Daemon and lock source | `packages/claude-dev-env/go/internal/daemon/` | `packages/claude-dev-env/go/internal/daemon/` |
| End-to-end test | `packages/claude-dev-env/bin/cde-hooks-daemon.e2e.test.mjs` | `packages/claude-dev-env/bin/cde-hooks-daemon.e2e.test.mjs` |

## 1. Quick health check

Run on Windows (PowerShell):

```powershell
$exe = "$env:USERPROFILE\.claude\hooks\cde-hooks.exe"
& $exe check-install
& $exe ping
$ep = Get-Content (Join-Path $env:LOCALAPPDATA "cde-hooks\endpoint.json") -Raw | ConvertFrom-Json
"pid=$($ep.pid) addr=$($ep.address) gh_proxy_active=$([bool]$ep.gh_proxy_addr)"
```

Run on macOS / Linux:

```bash
~/.claude/hooks/cde-hooks check-install
~/.claude/hooks/cde-hooks ping
cat "${XDG_RUNTIME_DIR:-$HOME/.claude/state}/cde-hooks/endpoint.json" | python3 -c "import json,sys; d=json.load(sys.stdin); print('pid=', d.get('pid'), 'addr=', d.get('address'), 'gh_proxy_active=', bool(d.get('gh_proxy_addr')))"
```

Healthy output shows `check-install` exit `0`, `pong`, a live `pid`, and `gh_proxy_active=True` when a token file is present.

## 2. Symptom lookup and fixes

| Symptom | Cause | Fix |
| --- | --- | --- |
| `ping` hangs or fails | Stale `endpoint.json` or `serve.lock` left after a crash | Run `cde-hooks stop`, delete `<state dir>/endpoint.json` and `<state dir>/serve.lock`, and trigger one hook call so a fresh daemon starts. |
| `gh_proxy_active=False` | Missing or empty token file | Recreate the token file (section 3), restrict permissions to your user, and run `cde-hooks stop`. |
| GitHub hooks return `401` | Stale proxy token or mismatched hook environment | Run `cde-hooks stop` and trigger a fresh hook call so callers pick up the current endpoint token. |
| GitHub hooks return `403` | Request blocked by proxy policy (merge, auto-merge, enqueue, force-push, deleting `main`/`master`, duplicate JSON keys) | Inspect `packages/claude-dev-env/go/internal/ghbroker/proxy.go` and route approved writes through the authorized workflow. |
| Expired GitHub token errors from upstream | Saved token expired or was revoked | Refresh the token file (section 3) and run `cde-hooks stop`. |
| Honest command blocked | False match in shell, merge, or image policy | Reproduce with `cde-hooks call claude PreToolUse` (section 4), inspect `packages/claude-dev-env/go/internal/policy/`, and add a regression test with the fix. |
| Flashing console windows on Windows | An entry invokes `python.exe` on Windows | Re-run the installer so all four app configs point at `cde-hooks.exe` (and `pythonw.exe` for any Antigravity Python fallback). |
| App config lost daemon entries | Another tool overwrote a config file | Re-run the installer (daemon mode defaults on whenever the native binary is installed). |
| A hook added by an update does not run | The daemon from before the update still answers. On macOS and Linux the installer runs `cde-hooks retire`, so the next call starts the new binary and the old daemon exits within 15 minutes of finishing its last call. | Run `cde-hooks retire` and trigger one hook call. If the binary does not know `retire`, run `cde-hooks stop`. On Windows, see the next row. |
| Binary locked during Windows update | Active daemon holds `cde-hooks.exe` open | Run `cde-hooks stop`, rename the old binary to `cde-hooks.exe.old`, copy the new binary in place, trigger one hook call, and delete `cde-hooks.exe.old`. |

## 3. Refresh the GitHub proxy token file

Run on Windows (PowerShell):

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\.config\cde-hooks" | Out-Null
& "C:\Program Files\GitHub CLI\gh.exe" auth token | Set-Content -NoNewline "$env:USERPROFILE\.config\cde-hooks\github-token"
icacls "$env:USERPROFILE\.config\cde-hooks\github-token" /inheritance:r /grant:r "${env:USERNAME}:(R,W)" | Out-Null
& "$env:USERPROFILE\.claude\hooks\cde-hooks.exe" stop
```

Run on macOS / Linux:

```bash
mkdir -p ~/.config/cde-hooks
gh auth token > ~/.config/cde-hooks/github-token
chmod 600 ~/.config/cde-hooks/github-token
~/.claude/hooks/cde-hooks stop
```

Note that `gh.exe` on Windows stores its own login in Windows Credential Manager; full credential isolation requires running unattended agents in a cloud container or a separate Windows user account without that login.

## 4. Verify enforcement after recovery

Run on Windows (PowerShell):

```powershell
$exe = "$env:USERPROFILE\.claude\hooks\cde-hooks.exe"
'{"hook_event_name":"PreToolUse","tool_name":"Bash","tool_input":{"command":"echo hello"}}' | & $exe call claude PreToolUse
& $exe ping
'{"toolCall":{"name":"run_command","args":{"CommandLine":"git push --force origin main"}}}' | & $exe call antigravity PreToolUse
```

Expected results:
- `echo hello` exits `0` with empty stdout.
- `ping` prints `pong`.
- `git push --force origin main` prints `{"decision":"deny",...}`.

## 5. Roll back to legacy Python hooks

To return all managed hook entries to Python temporarily:

```powershell
$env:CDE_HOOKS_DAEMON = "0"
node "$env:USERPROFILE\.claude\plugins\marketplaces\claude-dev-env\packages\claude-dev-env\bin\install.mjs"
& "$env:USERPROFILE\.claude\hooks\cde-hooks.exe" stop
```

On macOS / Linux:

```bash
CDE_HOOKS_DAEMON=0 node ~/.claude/plugins/marketplaces/claude-dev-env/packages/claude-dev-env/bin/install.mjs
~/.claude/hooks/cde-hooks stop
```

Re-run the installer with `CDE_HOOKS_DAEMON` unset to turn daemon mode back on.

## 6. Run the automated proof suite

```bash
cd packages/claude-dev-env/go && go test -p 1 ./...
cd .. && node --test bin/managed-native-hooks.test.mjs bin/antigravity-hooks.test.mjs bin/cde-hooks-daemon.e2e.test.mjs
```
