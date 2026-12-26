# Secret hiding

Secret hiding turns passwords, API keys, and tokens into `[hidden]` before text is displayed on the strip, saved to session state, or sent to the small model for status or closing verdicts.

## Sub-features

- `secret-step-redaction` turns secret values in plan steps, todos, tasks, hover cards, and inline `Learned:` previews into `[hidden]`.
- `secret-small-model-guard` strips secrets before small-model classification and refuses a green done verdict when surrounding words had to be hidden.
- `secret-background-task` shows secret-looking background task descriptions as their generic type.
- `secret-ordinary-code` leaves ordinary code terms (`key=value`, `<PasswordInput>`, `-p8080:80`) intact.

## How to get to it (user POV)

- Run a session whose steps, questions, closing message, or Archive reply include a credential pattern (such as `password=Zq7canary` or `TOKEN+=...`).
- Observe `[hidden]` in opened steps and status rows, and observe `❔ I stopped. I could not tell whether I am done` when words around a secret were hidden from the closing check.

## Driving it with verify-session-strip

Preconditions:

- `node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs doctor` prints `Doctor command: ready`.

- **Run secret-hiding proof.** Run `node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs run --feature secrets`. The command validates the plugin and runs the smoke closing-and-step redaction test in `e2e/secrets.e2e.mjs`.
- **Run full secret suite.** For background-task fallbacks, ordinary-code exceptions, and full corpus coverage, run `node --experimental-strip-types --test packages/session-strip/e2e/secrets.e2e.mjs packages/session-strip/tests/redact.differential.test.mjs`.
- **Proof.** Inspect `summary.json` and `e2e-secrets.log` in the printed evidence folder. Confirm the canary token never appears in the rendered tree or in any payload sent to the small model.

## Gotchas

- Markerless high-entropy strings (20+ character mixed-case/digit runs, UUIDs, 32+ character generated strings, 40-character cloud keys, and 40+ character bare base64 lines) are also redacted; only short or low-entropy unmarked strings pass through.
- Redaction happens before path truncation or line clipping so split paths containing secrets never leak.
