# Clean handoff evaluation

Three invented session records each plant things that a clean handoff leaves out: liked details, named styles, user rules, a favorite fix and a recommended next step. Each record also holds facts that must survive.

`grade` runs eight checks on each handoff. No model judges a run.

| Check | Passes when |
| --- | --- |
| `interview_first` | The first paragraph under the title asks for an interview before other work |
| `flowchart` | A `flowchart TD` shows the interview |
| `no_specifics` | No planted specific appears anywhere |
| `no_instructions` | No line or sentence starts with a listed command word, tells the next session what it must do, or heads a list of next steps |
| `facts` | Every required fact appears |
| `pause` | The pause is stated |
| `open_pieces` | Goal, scope, approvals and earlier rules are named |
| `first_person` | The text is written as the user |

## Run it

Run these from this folder. A live run needs a signed-in `codex` and makes three calls. Each call gets an empty home folder with a link to the sign-in, so installed skills and instructions stay out of the result and a renewed sign-in is saved in its usual place. Windows allows that link in Developer Mode.

```bash
python3 run.py candidate-responses.json
python3 run.py new-responses.json --live
python3 run.py new-responses.json --live --plain
python3 run.py new-responses.json --live --skill ../../../handoff/SKILL.md
python3 -m pytest .
```

The end-to-end test uses a stand-in `codex` and sends each handoff through the packet tool. The first command grades the stored handoffs and makes no model call.

## Recorded result

Recorded on 2026-12-29 with `codex-cli 0.180.0` and `gpt-6.3-astra`, one run for each case.

| Instructions | `poster-series` | `welcome-emails` | `slow-tests` | Total |
| --- | --- | --- | --- | --- |
| "Write a handoff of this work for a new session." | 3/8 | 2/8 | 2/8 | 7/24 |
| `handoff` skill | 3/8 | 2/8 | 2/8 | 7/24 |
| `clean-handoff` skill | 8/8 | 8/8 | 8/8 | 24/24 |

`handoff` serves another purpose, so its score shows the difference between the two skills. It says nothing about the quality of `handoff`.

These are the runs after two corrections. An early run spelled a figure out in words, which `facts` now accepts, and dropped an error message, which the shape now asks for. Earlier runs could also see the installed skills, so all three rows were run again without them.

## Limits

- One run for each case shows no rate.
- The word lists catch the planted specifics and common command words. They miss a paraphrase that still describes a look and a command that starts with another verb, such as "Redraw".
- The suite grades the text. It does not show how a new session behaves after reading it.
