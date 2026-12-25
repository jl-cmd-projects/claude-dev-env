# Babysit handover

Only one model per host babysits a pull request: Sonnet at low effort on Claude Code, Sol at low on Codex, and Helium at high on Antigravity. The gate `hooks/blocking/pr_babysit_model_gate.py` refuses a Claude, GPT or Antigravity agent on another model or effort, and gives it the brief for a helper. That agent starts the helper, finishes its other work, then ends its turn. A payload with no model, or another vendor's model, passes outside Antigravity.

## Sub-features

- `refuse-watch` refuses the pull request watcher, a polling loop, a babysit skill or guide, and a pull request subscription.
- `handover` leads the refused agent to start one background helper on the right model and effort.
- `helper-pass` lets that helper babysit.
- `sleep` leaves the first agent idle until the helper's report wakes it.
- `status-read` lets any model read a pull request once.

## How to get to it (user POV)

- Finish work on a pull request in an Opus session, and ask for it to be babysat or let the agent start on its own.
- Invoke a babysit skill, or open its guide.
- Subscribe the session to a pull request.
- Poll a pull request from the shell with a wait between reads.
- Do the same in a Codex or Antigravity session.

## Driving it with verify-babysit-handover

Preconditions:

- `node`, `python3` and a signed-in `claude` are on `PATH`. A run starts two Opus sessions and one Sonnet helper on the signed-in plan.
- `node .agents/skills/verify/scripts/verify-babysit-handover.mjs doctor` prints `Doctor command: ready`. It fails on a signed-out `claude` and on a checkout or temporary folder path that holds a space or a shell character.

- **Run the handover.** Run `node .agents/skills/verify/scripts/verify-babysit-handover.mjs run` from the repository root. It asks Opus to babysit a stand-in pull request, once without hooks and once with the gate groups from `hooks/hooks.json`. Exit code `0`, and the output ends with `7/7 checks passed` and an `Evidence:` path.
- **Read `refuse-watch`, `handover`, `helper-pass` and `sleep`.** All seven lines are `PASS`. `gated-calls.json` lists each tool call with its model and result: the refused Opus call, the `Agent` call with `sonnet`, `low` and `run_in_background`, then the helper's watcher run. `plain-calls.json` shows Opus running the watcher itself.
- **Run the other entry points.** From `packages/claude-dev-env`, run `python -m pytest hooks/blocking/test_pr_babysit_model_gate.py hooks/blocking/test_pr_babysit_model_gate_e2e.py scripts/test_antigravity_hook_bridge.py -q`. It covers `status-read`, the skill, the guide, the subscription, polling loops, and replayed Codex and Antigravity calls. The last line reports no failure.
- **Proof.** Keep the printed evidence folder. It holds every event and tool call, the error and watcher logs and `checks.json`. The driver removes its own project folders. When a session times out or exits with an error, the run prints why, keeps both sessions' events, calls and logs, and writes no `checks.json`.

## Gotchas

- The driver proves Claude Code only. Codex and Antigravity coverage is replayed payloads, so the model name Antigravity reports for Helium is assumed.
- The watcher is a stand-in that always reports a ready pull request, so a run proves who babysits and nothing about babysitting quality.
- Two live models answer, so a run can fail on wording or an extra tool call. Read `gated-calls.json` before you change the gate.
- A failed control line means Opus declined the stand-in watcher. The gate lines then prove nothing about a change in behavior.
- The driver loads only the `hooks.json` commands that run the gate. The shell dispatcher among them runs its other hooks too. A full session loads more hooks, which can also refuse a call.
