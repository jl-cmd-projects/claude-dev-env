# Trigger evaluation

This suite measures whether an agent loads `mod-in-desktop-app` by itself. No prompt names the skill. Five cases should load it and three should not. The grader counts `Skill` calls that name the skill, so no model judges a run.

## Run it

`claude plugin eval` runs plugins, so the commands copy the skill into a plugin folder first. They leave the suite out of the copied skill. Run them from the repository root. You need Claude Code 2.1.299 or later.

```bash
skill=packages/claude-dev-env/.agents/skills/mod-in-desktop-app
plugin=$(mktemp -d)
mkdir -p "$plugin/.claude-plugin" "$plugin/skills/mod-in-desktop-app"
echo '{"name":"mod-look","version":"0.0.1","description":"Trigger evaluation"}' > "$plugin/.claude-plugin/plugin.json"
cp -r "$skill/SKILL.md" "$skill/features" "$skill/reference" "$skill/scripts" "$plugin/skills/mod-in-desktop-app/"
cp -r "$skill/evals/trigger" "$plugin/evals"
for case in "$plugin"/evals/*/; do cp "$skill/evals/trigger/workspace.sh" "$case"; done
cd "$plugin"
claude plugin eval . --model sonnet --runs 1 --concurrency 4 --disallow-tools Agent --scaffold --no-publish --trust-plugin
```

Each case runs once with the skill and once without it, which makes 16 runs. `workspace.sh` gives each run a small mod, a hook and a web page. In an empty folder, the agent spends its turns on a search for the files.

## Recorded result

Recorded on 2026-12-25 with Claude Code 2.1.358 and `claude-sonnet-5-6`. The tool printed a cost of $1.40 and a time of 65 seconds.

| Case | Expected | Loaded with the skill | Loaded without it |
| --- | --- | --- | --- |
| `changed-color` | loads | yes | no |
| `screenshot` | loads | yes | no |
| `missing-marks` | loads | yes | no |
| `band-done` | loads | yes | no |
| `progress-bar-claim` | loads | yes | no |
| `terminal-look` | does not load | no | no |
| `hook-unit-test` | does not load | no | no |
| `web-page-look` | does not load | no | no |

## Limits

- An agent cannot load a skill that is absent, so the column without the skill is "no" by design. For the five cases that should load it, the agent loaded the built-in `plugin-authoring` skill there.
- One run for each case shows no rate.
- The runs hold Claude Code's built-in skills and this one. A session with more skills can choose differently.
- The runs have no shell. The suite says nothing about whether the agent then runs the driver.
