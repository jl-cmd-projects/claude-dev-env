# claude-dev-env

Consistent development standards for Claude Code across every repo. Install once, get TDD enforcement, code quality hooks, specialized agents, and battle-tested rules everywhere.

## Quick Start

### Session updates on Linux

For Claude Code, Antigravity and Codex CLI with default Claude and Codex homes, run this once as the account that starts sessions. It needs Python 3.11+, GNU coreutils, Git, Node and npm.

```bash
npx --yes --prefer-online --package=claude-dev-env@latest cde-session-skills install
```

Review the new SessionStart command if a client asks for trust. Each start checks npm, verifies a full install on first use, updates older releases and repairs missing package skills, then refreshes enabled plugin links. Named skills stay explicit. Run `python3 -I ~/.local/share/cde-session/session_skills.py disable` to remove these three registrations. Clients that cache their picker can read the files under `~/.claude/skills` until they reload.

For managed Codex Cloud, put the following command in the session startup instructions. It runs independently of any checkout. It uses separate Codex assets under `~/.local/share/cde-session` and exposes skills without changing the active Codex login or Codex hook settings. A full update also installs Claude and Antigravity hooks.

```bash
npx --yes --prefer-online --package=claude-dev-env@latest cde-session-skills cloud
```

The refresh log is `~/.local/share/cde-session/refresh.log`. If the registry check fails, the installed starter keeps a complete local skill set available and retries on the next start.

### ChatGPT cloud skills

#### Personal skills that read the latest npm release

In [ChatGPT Work](https://learn.chatgpt.com/docs/build-skills), select
`@skill-creator` and send this request. Save and enable both skills.

```text
Create personal skills named cleanup and target-sweep. For each, set
policy.allow_implicit_invocation to false in agents/openai.yaml.
Use the following fixed commands.

cleanup
npx --yes --cache=./npm-cache --registry=https://registry.npmjs.org/ claude-dev-env@latest --cloud-plugin --read cleanup

target-sweep
npx --yes --cache=./npm-cache --registry=https://registry.npmjs.org/ claude-dev-env@latest --cloud-plugin --read target-sweep

On each invocation, run the matching command in a fresh temporary directory
outside the project in the cloud terminal, then return to the project.
Use the first output line as the skill directory for references and scripts.
Follow the remaining instructions on my requested target. If the command
fails, stop and show the error. Remove the temporary directory after
finishing with the skill and its supporting files.
```

This needs a cloud terminal with Node.js, npm and registry access. The
two names stay in your account. Each command requests the latest published
instructions when you use it. New skill names need separate setup.

In a fresh ChatGPT chat, type `@` and select each skill by name. In the
Codex CLI or IDE, use `$` to select an available skill. Ask for just the
directory and instructions without running the workflow.

#### Private snapshot without automatic updates

Run this once on a computer where Codex is signed in to the ChatGPT
account and workspace you use for cloud chats. Use a Codex version with
private plugin sharing. The command uses Node.js and the Codex CLI.

```bash
npx claude-dev-env@latest --cloud-plugin
```

This uploads the package's skills and their supporting files as a private
plugin. Claude, Antigravity, Git hooks and local agent settings keep their
current configuration. Repeating the command checks the existing plugin
and leaves its contents intact.

The installer starts a second Codex process, checks every skill in the
account plugin and compares the bodies of `cleanup` and `target-sweep`
with the package. A failed account check exits with an error. If a cloud
computer rejects account requests, run the command in your signed-in
desktop terminal.

To check delivery, start a fresh cloud chat and search the skill picker
for `claude-dev-env:cleanup` and `claude-dev-env:target-sweep`. Ask the
agent to read both through the hosted catalog without running them.
Account verification covers the plugin service. Each host controls
which plugins appear in its picker.

To inspect the plugin offline, add `--export NEW_DIRECTORY`. This writes
a new folder and makes no account requests.

### Local prerequisites

- **Node.js 18+** (includes `npx`)
- **Python 3.11+** (for hook scripts)
- **Claude Code CLI** installed and working

### Install

```bash
npx claude-dev-env
```

That's it. The installer will:

1. Detect your Python 3 command (`python3`, `python`, or `py -3`)
2. Copy rules, docs, commands, and hooks to `~/.claude/`; copy agents and skills to `~/.agents/` and point `~/.claude/agents` and `~/.claude/skills` at that home
3. Copy hook scripts to `~/.claude/hooks/`
   Git hook shims land in `~/.claude/hooks/git-hooks/`, and the installer sets the global `core.hooksPath` to that folder unless it already points elsewhere. `--no-git-hooks` leaves both out and unsets `core.hooksPath` when it points at this install's `git-hooks` folder. Pass it for a service account that runs the installer.
4. Merge hook groups into `~/.claude/settings.json` (preserves your existing hooks)
5. Write a manifest to `~/.claude/.claude-dev-env-manifest.json` for clean uninstall
6. Copy Codex exec-policy files into `~/.codex/rules` (`CODEX_HOME/rules` when that variable is set)
7. Install the DeepStack plugin from `jl-cmd-projects/DeepStack` for Claude Code (`claude plugin install deepstack@DeepStack`) and Codex (`codex plugin add deepstack@DeepStack`), and copy that plugin into `~/.cursor/plugins/deepstack` with its SessionStart hook and the first-task command registered in `~/.cursor/hooks.json`
8. Install Anthropic's security-guidance plugin from `anthropics/claude-plugins-official` for Claude Code (`claude plugin install security-guidance@claude-plugins-official`), which reviews each edit, turn, and commit the agent makes for security problems. `--no-security-guidance` or `CDE_INSTALL_SECURITY_GUIDANCE=0` skips it
9. Install the Pele Mermaid renderer npm package into `~/.claude/tools/pele` (`npm install pele`), or update it when the registry holds a newer version. `--no-pele` or `CDE_INSTALL_PELE=0` skips it, and `--uninstall` removes the folder
10. Install the drawer-core, usage-wrapup, and subagent-models plugins from the `jl-cmd-projects/mod-deck` marketplace for Claude Code. Once each one installs, the older `usage-wrapup@claude-dev-env` or `subagent-models@claude-dev-env` copy is uninstalled, as is any copy installed under the former `claude-mods-framework` marketplace name, and a home that cannot reach the marketplace keeps its older copy. `--no-usage-wrapup` or `CDE_INSTALL_USAGE_WRAPUP=0` skips usage-wrapup, and `--no-subagent-models` or `CDE_INSTALL_SUBAGENT_MODELS=0` skips subagent-models. drawer-core installs whenever either of them does, and skipping both skips it
11. Install the curated ibelick-skills plugin (`extract-taste`, `create-canvas`, `device-frames`, `baseline-ui`) from `jl-cmd-projects/ibelick-skills` for Claude Code (`claude plugin install ibelick-skills@ibelick-skills`) and Codex (`codex plugin add ibelick-skills@ibelick-skills`). `--no-ibelick-skills` or `CDE_INSTALL_IBELICK_SKILLS=0` skips it
12. Install the session-strip plugin from this repository's marketplace for Claude Code (`claude plugin install session-strip@claude-dev-env`), which shows a session's steps and questions above the message box, and the [standing-rules](packages/standing-rules/README.md) plugin. The step also turns on auto-update for every plugin of that marketplace; `"autoUpdate": false` on `extraKnownMarketplaces.claude-dev-env` in `~/.claude/settings.json` keeps it off. `--no-session-strip` or `CDE_INSTALL_SESSION_STRIP=0` skips the strip, and `--no-standing-rules` or `CDE_INSTALL_STANDING_RULES=0` skips the standing rules

### Selective Install

Use `--only` with one or more groups:

```bash
npx claude-dev-env --only core             # dev standards, hooks, agents, commands
```

| Group | What's included |
|-------|----------------|
| `core` | Rules, docs, commands, agents, all hooks, Codex exec-policy files |

Run `node bin/install.mjs --help` for the group list, including any group a
declared dependency package contributes.

The installer reads only flags. A bare path argument such as `npx claude-dev-env .`
carries no meaning: the run lands in `~/.claude` the same way. Select another root
with `--target DIR`, `--profile ID`, or the `CLAUDE_CONFIG_DIR` environment variable.

An installer older than the installed version stops before it changes anything. Add `--allow-downgrade` to go back to an older version on purpose.

### Verify

Start a new Claude Code session. You should see hook activity on your first prompt (code-rules-reminder, hook-structure-context). Run `/sr-loop` to confirm commands loaded.

In native Codex, start a session after installing the core package. In `/hooks` (desktop Settings → Hooks), inspect `open_tasks_stop_gate.py` under both `Stop` and `SubagentStop`. Review each definition the client marks for trust. For work already in progress, save the session, then resume it in a freshly started client to load the installed registrations.

When closing prose reports unfinished work, the hook asks once for a check against the user's assignment. A worker can take an authorized next action, report the specific decision it needs, or close a completed task. The [phrase list](packages/claude-dev-env/hooks/hooks_constants/codex_continuation_constants.py) and [completion receipts](tests/behavior/codex_stop_continuation/README.md) cover both events. To roll back, install the previous package version with `npx claude-dev-env@<previous-version> --only core --allow-downgrade` and resume in a fresh client. [Codex hook events and trust](https://learn.chatgpt.com/docs/hooks)

For ChatGPT Work Cloud, use the [cloud pstack startup verification](docs/references/cloud-pstack-startup.md).
The local installer does not register skills with the cloud catalog or enable
plugin shell hooks in cloud orchestration.

### Update

Run the same command again. It overwrites existing files and updates hook entries in place:

```bash
npx claude-dev-env
```

### Uninstall

Removes only the files this package installed (tracked via manifest) and cleans hook entries from `settings.json`:

```bash
npx claude-dev-env --uninstall
```

### Bootstrap the project-path registry (one-time, post-install)

The Everything search command and the untracked-repo detector both read `~/.claude/project-paths.json`. That file maps short repository names to absolute paths. It is per-user data and is not committed here.

After installing or updating `claude-dev-env`, run the bootstrap script once to populate the registry by scanning for `.git` directories with Everything's command-line binary:

```bash
python packages/claude-dev-env/scripts/setup_project_paths.py
```

Requirements:

- Everything (from voidtools) installed with its service running
- `es.exe` available on `PATH`

The script discovers candidate repos via `es.exe`, filters out ephemeral locations (`temp`, `tmp`, `worktree`, `node_modules`, `.cache`, `$recycle.bin`), shows the proposed mapping, and writes `~/.claude/project-paths.json` only after you confirm at the prompt. The file is atomically replaced on write and merges with any entries already present.

Once the registry is populated, run:

```bash
python "${CLAUDE_SKILL_DIR}/scripts/everything_search.py" <repo-name> <search arguments>
```

An exact repository name becomes one absolute path. The command then starts `es.exe`. Put the search scope in the first argument. An options-only request exits before `es.exe` starts.

## What This Solves

Without shared config, every repo needs its own `.claude/rules/`, `.claude/hooks/`, `.claude/agents/`, etc. That means:

- Duplicated config across 5+ repos
- Drift when you update standards in one place but forget others
- New repos start with zero guardrails

This package centralizes all general-purpose Claude Code config. Project-specific rules still live in each repo's `.claude/` directory and merge with these.

## What's Included

### Rules

Behavioral rules loaded into every session.

| Rule | What it does |
|------|-------------|
| `anti-corollary-tests` | Each test carries information; skip corollary matrices |
| `bdd` | Discovery, illustration, and should-style specifications around the TDD loop |
| `cleanup-temp-files` | Remove scratch files after tasks complete |
| `code-standards` | Point at CODE_RULES.md for review and code generation |
| `correction-lens` | Every correction becomes a control at the highest layer that can hold it |
| `destructive-commands` | Allowed removal forms, and destructive literals kept out of command strings |
| `doc-inventory-integrity` | A doc that inventories code stays in step with the directory |
| `docstring-prose-matches-implementation` | A docstring's enumeration covers every behavior the body applies |
| `failure-blast-radius` | Name what a raise stops: the run, or one member of a batch |
| `falsify-before-green` | A check's green counts once that check ran red on a named break |
| `filesystem-search` | Every filesystem search names a scope |
| `long-horizon-autonomy` | Carry a long or unwatched run to completion |
| `no-contrast-framing` | State what is true; the rejected reading stays out |
| `no-cross-skill-duplicate-helpers` | A small launch helper can live in two skills; a large one gets one shared source |
| `orphan-css-class` | Every class name in generated markup has a matching selector |
| `paired-test-coverage` | Every public function in an established suite carries a behavioral test |
| `plain-illustrative-docstrings` | Docstring narrative reads plainly on the first pass |
| `pstack-models` | Portable role requirements for pstack delegation |
| `prompt-workflow-context-controls` | Prompt workflows stay low-context |
| `research-mode` | Settle each fact with the first permitted tool that reaches it, cite sources, use direct quotes |
| `shell-invocation` | Use pwsh, and keep shell substitution out of Bash commands |
| `testing` | Complete mocks, reference TEST_QUALITY.md |
| `verify-before-asking` | Answer with a tool what a tool can answer |
| `verify-runtime-state` | A runtime verdict rests on a live probe from this session |
| `windows-filesystem-safe` | Safe tree removal for read-only Windows files |
| `workers-done-before-complete` | A task stays open while a worker it spawned still runs |
| `workflow-substitution-slots` | Mark every per-call value in a workflow template |

### Codex exec-policy files

Starlark `*.rules` files Codex loads from `~/.codex/rules`. The package ships `claude-dev-env.rules` so a local `default.rules` stays in place.

### Cursor rule files

The installer writes no Cursor rule files. Cursor Agent reads a repository's own `AGENTS.md`, `CLAUDE.md`, `.cursor/rules`, and `.agents/skills`, and it reads `~/.cursor/rules` only for a workspace inside the home directory. A full reinstall moves the `~/.cursor/rules` files an older install generated into the run backup.

### Task usage report

Use the [task usage report guide](docs/guides/task-usage-report.md) to record task outcomes and compare cost per passed task.

### Docs

Reference documents that rules and agents point to for detailed standards.

| Document | Coverage |
|----------|----------|
| `CODE_RULES.md` | Hook-enforced rules, naming conventions, config patterns, type hints, readability rubric |
| [`code-rules/`](packages/claude-dev-env/docs/code-rules/README.md) | Feature map with check ownership, triggers, proof, and exceptions |
| `TEST_QUALITY.md` | Test writing standards, mock completeness, assertion patterns |
| `REACT_PATTERNS.md` | Component architecture, hooks, state management conventions |
| `DJANGO_PATTERNS.md` | Model patterns, view architecture, ORM best practices |
| `BDD_DISCOVERY_PROTOCOL.md` | Example Mapping to find test ideas before code |
| `BDD_SCENARIO_QUALITY.md` | Seven patterns for clear, focused scenarios |
| `BDD_TEST_LAYOUT.md` | Describe, when, and should layout for readable suites |
| `agent-spawn-protocol.md` | The one worker brief and the report it sends back |
| [`model-choice/`](packages/claude-dev-env/docs/model-choice/README.md) | Which model and effort for a job, escalation, caching, fan-out, measuring, and API compatibility |
| `codex-compatibility.md` | The bridge from this source tree to Codex-compatible output |
| `high-trust-agent-delivery.md` | The layered-controls model behind the correction lens |
| `host-pool-health-monitor.md` | Kernel pool counters and handle pressure on a Windows host |
| `wsl-docker-cowork-starter-matrix.md` | Host memory attribution under WSL2 and Docker Desktop |

### Agents (4)

Specialized agent prompts for common development tasks. Claude Code automatically discovers these and makes them available for delegation.

| Agent | Role |
|---------|------|
| `poteto-agent` | Delegates to the installed pstack poteto-mode skill for the task in each call |
| `lean-worker` | Default worker for a task that only reads, searches, edits files, and runs shell commands |
| `dev-env-session` | Runs a worker under the claude-dev-env session prompt |
| `verifier` | Separate checker for delegated work: checks research and plans, and reproduces an issue before it confirms the fix |

The 8 personal agents this package shipped before `poteto-agent` are archived
under `.agents/agents-archived/`, each with a restore command in
[`ARCHIVE-MANIFEST.md`](packages/claude-dev-env/.agents/agents-archived/ARCHIVE-MANIFEST.md).

### Commands (1)

Slash commands for common workflows.

| Command | Purpose |
|---------|---------|
| `/sr-loop` | Loop /simplify then /code-review --fix until each pass is clean |

### Skills

Each skill lands under the agents home, and `~/.claude/skills` holds one link to each skill directory there. Plugin links in the agents home get no entry.
A skill whose `SKILL.md` frontmatter sets `disable-model-invocation: true` lands in `~/.claude/skills` alone, as its own copy, and stays out of `~/.agents/skills`. Claude Code, Cursor, and Grok then load it only when you name it, such as `/eli5`. Keeping it out of `~/.agents/skills` protects Codex and other scanners that ignore the flag; the skill's `agents/openai.yaml` sets `allow_implicit_invocation: false` for Codex. Antigravity Desktop `hub-2.42.0` omits skills with `disable-model-invocation: true` from `<skills>` and registers every shipped named-only skill through `~/.gemini/config/skills.json` with no symlinks or junctions. A later install moves an earlier `~/.agents/skills` copy into the prune backup, and returns the skill there once the flag is removed.
A declared dependency package can add more; `node bin/install.mjs --help` names the groups
that carry them.

| Skill | Purpose |
|-------|---------|
| `agent-hub` | See every agent session on the machine on one live page, sorted by who needs you, who is working and the time left |
| `agent-status-page` | Show what an agent is doing, its progress, the time left and whether its updates still arrive, on one page that turns red when updates stop |
| `agent-status-watchdog` | Nudge a working agent before its status page turns red, and flag the owner when the page turns red |
| `alwaysfix` | Keep a long automated job running while each obstacle it hits lands as a merged fix with an end-to-end test |
| `build-eval` | Evaluate skills with a direct Codex review suite or `claude plugin eval` |
| `clean-handoff` | Write an information-only handoff that opens with an interview and leaves out specifics that would steer the next session |
| `cleanup` | Run a 90% deletion and optimization pass on a target without breaking checks |
| `codex-cleanse` | [Preview or archive local Codex sessions on demand after seven days without activity](packages/claude-dev-env/.agents/skills/codex-cleanse/SKILL.md) |
| `context-audit` | Inventory every file an agent loads from a checkout and list what to clean up |
| `correction` | Turn a correction into a short handoff brief for a corrections intake |
| `e-code-review` | Code review at five levels matching the built-in `/code-review` recipes |
| `e-simplify` | Cleanup pass on the current diff for reuse, simplification, and efficiency |
| `e-swarm` | Run a swarm of parallel agents collaborating through a shared message board |
| `e-teamwork` | Run a multi-agent team from one approved brief, with gated milestones and a final end-to-end audit |
| `efficient-review` | Review a branch from the installed skill. On Claude the plan selects opus at low effort and the full profile |
| `eli5` | Beginner-friendly presentation with large visuals and minimal text |
| `everything-search` | Fast Windows file search through the Everything es.exe tool |
| `fetch-large-file` | Fetch a file too large for a connector's download tool over HTTPS, check its size and md5, and revoke the link |
| `fresh-branch` | Fresh branch from origin/main in an isolated worktree |
| `full-send` | Draft, tighten or audit an unattended agent prompt for delivery through an open PR |
| `grok-spawn` | Spawn headless grok worker fleets through preflight and batch spawn |
| `handoff` | Pause work and write a first-person handoff for a new session in a different environment |
| `issue-tracker` | File, update, and close GitHub work as one epic with native sub-issues |
| `mod-in-desktop-app` | Run the Claude desktop app with no sign-in and save the window it draws for a mod |
| `mod-playbooks` | Drive a mod, open its menus and panes, and capture each screen |
| `orchestrator` | Turn the session into an advisor-orchestrator that spawns executor subagents. `/orchestrator-refresh` routes to its refresh reference |
| `pr-lifecycle` | Steps to open, split, review, publish, or merge a pull request |
| `pr-visual` | Review a PR's summary and code, then display an interactive diagram or data chart with visual drilldowns. Ships with full and core installs |
| `webgl-presents` | Build animated WebGL presentations as single HTML files that open offline. Ships with full and core installs |
| `privacy-hygiene` | Full-repo sweep for personal data and secrets before a commit or post |
| `recovering-codex-startup` | Diagnose Windows Codex startup with fresh read-only process evidence |
| `repairing-hook-boundaries` | Repair Claude and Codex hook failures at the first failing boundary |
| `search-before-acting` | Search for what already does an ask and report it in four points before acting |
| `second-account-workers` | Run local Claude workers through the second-account picker |
| `suggest` | Pick the single highest-impact follow-up if no other follow-up were possible |
| `target-sweep` | Route any target across the companion automation repo or `claude-dev-env` to its playbook for consolidation, P95 tuning, structural guards, property tests, and E2E proof |
| `skill-builder` | Author a skill package to the house conventions |
| `step-notes` | Turn the step-note gate on or off |
| `sync-dev-env` | Install claude-dev-env, link plugin skills into a running session, and schedule a daily re-sync |
| `syncing-submodules` | Record a submodule's current commit in its parent repository |
| `task-build` | Gather open session tasks and register them on the task list |
| `team-advisor` | Standing reviewer for a session and the subagents it spawns |
| `test-runner` | Run pytest or Playwright through the repository's test command |
| `usage-pause` | Pause until the usage window resets |
| `windows-scheduled-task` | Register a repeating headless Windows task with a documented teardown |
| `work-board` | Check a board record of every channel and its threads and tasks: what needs you first, which threads went quiet, and a link on every row |

### Hooks

Automated enforcement that runs on Claude Code events. The installer detects your Python 3 command and rewrites hook paths to absolute `~/.claude/hooks/` paths in `settings.json`.

#### PreToolUse (before tool execution)

| Matcher | Hook | What it does |
|---------|------|-------------|
| Write\|Edit | `write-existing-file-blocker` | Warns before overwriting files that should be edited |
| Write\|Edit | `sensitive-file-protector` | Blocks writes to .env, credentials, and sensitive files |
| Write\|Edit | `hook-format-validator` | Validates hook file format on write |
| Write\|Edit | `run_all_validators` | Runs the full validation suite (30+ checks) |
| Write\|Edit | `code_rules_enforcer` | Blocks CODE_RULES.md violations (comments, magic values, imports) |
| Write\|Edit | `tdd-enforcer` | Prompts TDD confirmation when writing production code |
| Write\|Edit | `state-description-blocker` | Blocks historical/comparative language in comments and .md files |
| Edit | `migration-safety-advisor` | Warns about risky database migration patterns |
| Bash | `destructive-command-blocker` | Blocks rm -rf, git reset --hard, and other destructive commands |
| Bash | `block-main-commit` | Blocks direct commits to main/master branch |
| Bash | `test-preflight-check` | Validates server health and database before test runs |
| Bash\|PowerShell\|GitHub PR tools | `pr_lifecycle_skill_gate` | Denies a second open `Follow-up to #N` pull request for one parent, and an oversize or off-`main` one with no stated reason |
| Bash\|PowerShell\|mcp__\*__resolve_review_thread\|mcp__\*__pull_request_review_write | `resolve_thread_reply_gate` | Denies a review thread resolve, through either MCP resolve route, a shell resolveReviewThread mutation, or a `ccr/comments/<id>/resolve` call, until a reply on that same thread posted after the last user prompt and the thread's last resolve |
| Bash\|PowerShell\|GitHub PR tools | `pull_request_judge` | Has a model read a pull request before it opens, and denies a second functional item, unit test bloat, or a missing end-to-end proof |
| Task\|Agent | `parallel-task-blocker` | Limits concurrent Task/Agent delegations |
| AskUserQuestion | `attention-needed-notify` | Desktop notification when Claude needs your input |
| mcp__hearthbot__start_thread_session | `thread_spawn_pace_hook` | When the five-hour (if the account has one) or seven-day usage window runs ahead of its clock after its first 10%, or usage cannot be read, moves the thread to Opus 5.6 at low effort |
| mcp__ccd_session__start_session | `cloud_start_route_hook` | Adds a note to a desktop cloud start that names no environment, with the start command the checkout declares in `.claude/cloud-start.json` |
| Agent\|Task\|mcp__hearthbot__start_thread_session\|multi_agent_v1__spawn_agent\|Workflow\|mcp__github__actions_run_trigger | `spawn_readiness_hook` | Adds a reminder to an agent spawn when the transcript shows no read step since the request or no answer to an interactive question (AskUserQuestion, a decision card, or a widget). The spawn runs with its normal permission flow. A brief line that starts `Scope settled:` passes the scope check, and the hook logs it. A workflow dispatch counts when its inputs carry a `prompt`. A Codex spawn gets one reminder, because Codex documents its transcript format as unstable for hooks |
| Artifact\|Skill\|mcp__claude-artifacts__guide | `artifact_template_pointer` | Adds one paragraph routing by scope: a self-updating page for work someone watches, a fresh drawing for a status or progress report, one flow, one comparison or an explainer unless the person asks for another shape, the decision page for questions, and the template README for any other page, when a session starts an artifact page (an `Artifact` quickstart, the artifacts guide tool or the `artifact-design` skill) |
| Bash\|PowerShell | `npx_pele_guidance` | When a command runs `npx pele`, which fails because pele is a library with no command, adds a Node snippet that renders with the installed copy, or points to the pele.run playground when no copy is installed. The command runs with its normal permission flow |
| Bash\|PowerShell\|mcp__\*__create_pull_request | `pieces_per_level_note` | When a `git commit` subject or a pull request title joins verb-led clauses, or a pull request body holds several without/with proof pairs or bold-led topic bullets, adds one note that names the pieces and says each gets its own commit and its own pull request based on `main`. Never blocks |
| * | `step_note_gate` | Off by default; after `/step-notes on`, asks for a short status line before each tool call |

Start a prompt in a Claude cloud chat with `--ignore-usage` to skip usage-based thread routing for that chat. For example, send `--ignore-usage Start a thread to check the docs.` The flag also applies to later turns and resumes of the same chat. Other chats still use usage-based routing. Provider limits and the model's allowed effort still apply.

#### Other Events

| Event | Hook | What it does |
|-------|------|-------------|
| SessionStart | `plugin-data-dir-cleanup` | Cleans stale plugin data on session start |
| Stop | `attention-needed-notify` | Desktop notification when Claude stops |
| Stop | `hedging-language-blocker` | Blocks responses with hedging language (anti-hallucination) |
| SessionEnd | `session-end-cleanup` | Cleans temporary state on session end |
| ConfigChange | `config-change-guard` | Guards against accidental settings changes |
| PostToolUse (Write\|Edit) | `auto-formatter` | Auto-formats Python (ruff/black) and JS (prettier) on write |
| Notification | `claude-notification-handler` | Routes Claude Code notifications to desktop |

#### Validators Module

The `hooks/validators/` directory contains 30+ individual check modules with a full test suite:

Abbreviations, code quality, comments, file structure, git conventions, magic values, mypy integration, PR references, Python antipatterns, Python style, React patterns, ruff integration, security, TODO tracking, type safety, useless test detection, and more.

## Also Available as a Plugin

If you prefer the Claude Code plugin system over npm:

```bash
claude plugin install jl-cmd/claude-dev-env
```

## Recommended Companion Plugins

These plugins provide additional skills and capabilities that complement this config:

```bash
claude plugin install anthropics/claude-code-plugins        # Official: frontend-design, code-review, playwright, hookify, skill-creator, claude-md-management, serena, pyright-lsp, typescript-lsp, claude-code-setup
claude plugin install anthropics/claude-code-workflows      # Official: python-dev, ui-design, unit-testing, context-management, agent-teams, and more
claude plugin install jl-cmd/claude-workflow                # Workflow definitions with YAML schemas
```

Run `node bin/install.mjs --help` for the group list this build defines.

GSD (project management) is available as an npm package:
```bash
npx get-shit-done-cc
```

## Customization

Installed rules merge with your project's `.claude/` config. To override a rule for a specific project, create a rule with the same filename in your project's `.claude/rules/` directory.

Installed hooks run alongside any hooks already in your `settings.json` or `settings.local.json`. The installer preserves existing hook entries.

## Requirements

- Node.js 18+ (for the installer)
- Python 3.11+ (for hooks)
- Claude Code CLI

## License

MIT
