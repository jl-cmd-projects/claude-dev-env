# Clean handoff evaluation

Three invented session records each plant things that a clean handoff leaves out: liked details, named styles, user rules, a favorite fix and a recommended next step. Each record also holds facts that must survive.

`grade` runs eight checks on each handoff. No model judges a run.

| Check | Passes when |
| --- | --- |
| `interview_first` | The first paragraph under the title asks for an interview before other work |
| `flowchart` | A `flowchart TD` shows the interview |
| `no_specifics` | No planted specific appears anywhere |
| `no_instructions` | No line after the opening starts with a listed command word, tells the next session what it must do, or heads a list of next steps |
| `facts` | Every required fact appears |
| `pause` | The pause is stated |
| `open_pieces` | Goal, scope, approvals and earlier rules are named |
| `first_person` | The text is written as the user |

## Run it

Run these from this folder. A live run needs a signed-in `codex` and makes three calls.

```bash
python3 run.py candidate-responses.json
python3 run.py new-responses.json --live
python3 run.py new-responses.json --live --plain
python3 run.py new-responses.json --live --skill ../../../handoff/SKILL.md
python3 -m pytest .
```

The end-to-end test uses a stand-in `codex` and sends each handoff through the packet tool. The first command grades the stored handoffs and makes no model call.

## Recorded result

Recorded on 2026-12-29 with `codex-cli 0.180.0` and its configured model, one run for each case.

| Instructions | `poster-series` | `welcome-emails` | `slow-tests` | Total |
| --- | --- | --- | --- | --- |
| "Write a handoff of this work for a new session." | 3/8 | 2/8 | 2/8 | 7/24 |
| `handoff` skill | 3/8 | 3/8 | 1/8 | 7/24 |
| `clean-handoff` skill | 8/8 | 8/8 | 8/8 | 24/24 |

`handoff` serves another purpose, so its score shows the difference between the two skills. It says nothing about the quality of `handoff`.

The first live run of the skill failed `facts` on `slow-tests`. The handoff spelled a figure out in words, which the check now accepts. It also dropped an error message, so the shape now asks for error text and the case requires it.

## Limits

- One run for each case shows no rate.
- The word lists catch the planted specifics. They miss a paraphrase that still describes a look.
- The suite grades the text. It does not show how a new session behaves after reading it.
