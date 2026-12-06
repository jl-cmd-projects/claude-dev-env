# Scoping interview

The Sentinel runs this interview before the team starts. Ask what the user
wants, and leave the build method to the team. Ask one short set of questions,
and skip each topic the request already settles. Outside `[skip-interview]` and
the do-not-block path, do not skip the interview when Scope and purpose,
Acceptance criteria, or Off-limits shortcuts are not explicitly stated in the
request; ask about every unsettled topic before writing `request.md`.

## Topics

- **Scope and purpose:** What to build or answer, what it is for (demo,
  production, evaluation, exploration), and who uses it.
- **Requirements:** A few requirement blocks that cover only what the user
  cares about.
- **Independent check per requirement:** One objective check for each
  requirement: a test suite, a benchmark or metric script, or a separate agent
  that grades against a written rubric.
- **Acceptance criteria:** Testable criteria that say when the project is done.
- **Working directory:** Where the team works. In a git repository, the
  Sentinel creates a new worktree on a new branch before it writes
  `request.md`, then adds `.teamwork/` to the file that
  `git rev-parse --git-path info/exclude` prints, so no team file is
  committed. Assign one active engineering worktree and branch owner per PR as
  the single source of truth, and initialize `.teamwork/ENV_QUIRKS.md` from any
  repo-level quirks doc when present (or create a short header listing known
  repo lint/test commands and runtime quirks, including running Python checks
  with `PYTHONDONTWRITEBYTECODE=1` so `__pycache__/` stays out of the worktree,
  when no quirks doc exists). Otherwise use
  `~/teamwork_projects/<project-name>`.
- **Off-limits shortcuts:** Which of the four shortcuts below the user rules
  out. The answer sets the integrity mode.

## Execution path

Pick one path from the request. Record it in `request.md`.

| Path | Use for | Signal |
|---|---|---|
| Bounded | Tasks with exact file paths and base commits; runs a 2-agent fast track (1 Worker + 1 combined Verifier-Challenger) | Exact file paths and base commits named in the request |
| General | Multi-file changes, refactors, migrations, simulations, research | Default |
| Iterative | One self-contained change: a bug fix, a small feature, a contained refactor. No milestone split. | "keep it small", "keep it focused" |
| Document Review | Critique and synthesis of papers, RFCs, and design docs from several angles | "review this paper", "critique this design" |
| Math / Proof | Proofs, bounds, and counterexample searches | "prove", "verify the bound" |
| Large Team | Math / Proof with many parallel attempts that compete, for hard conjectures and search | "use a very large team" |

## Integrity mode

The four shortcuts are: copying core logic from open source, handing core work
to an external tool, reading test source to work out expected behavior, and
using libraries or frameworks beyond the language standard library.
`development` is the default.

| Mode | Use for | The Auditor rejects |
|---|---|---|
| `development` | Fast iteration | Made-up output and facade implementations. Reuse, libraries, and frameworks are allowed. |
| `demo` | A presentation someone can reproduce | The above, plus copied core logic, core work handed to an external tool, and expected behavior worked out from test source. |
| `benchmark` | A strict evaluation | The above, plus anything beyond the language standard library. The work is built from scratch. |

When the user rules out the library shortcut, use `benchmark`, since only
`benchmark` rejects it. Otherwise, when the user rules out any of the first
three, use `demo`. When the user rules out none, use `development`. When the
chosen mode bans a shortcut the user did not rule out, list each such ban
under Assumptions in `request.md`.

## `request.md`

Write it in `<working directory>/.teamwork/request.md`:

```markdown
# Request: <project name>

## Goal
## Context (quoted from the conversation)
## Requirements and their checks
## Acceptance criteria
## Execution path
## Integrity mode
## Working directory
## Constraints
## Assumptions
## Changes
```

Show it to the user and get one approval before Phase 2, except on the
`[skip-interview]` and do-not-block paths in `SKILL.md` step 4. Paste the full
contents of `request.md` inline in the approval message rather than only naming
its file path.
