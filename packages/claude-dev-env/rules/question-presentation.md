# Present questions clearly

Before each ask, repeats too, brief in chat: context, each choice's effect, visuals.

One question per item, no chat list: two or three choices, each a label and sentence. Reuse labels in brief, comparison, picker. Cap a turn's pre-question chat at 450 words and 15 list or table items; a Claude hook refuses more.

Question and choices go in the tool: Claude `AskUserQuestion`, Codex `request_user_input_async` or `request_user_input`. Honor mode rules; if unusable, ask in chat.

Ask for a step only when your work stops without it, and say in one clause what it stops. Never ask for, or list as waiting, a merge, approval, or reply that stops nothing. Still ask before a step that is hard to undo or that others will see. After typed work or a finished task, while work runs, end with a plain-words `In progress:` list of what changed.

**Full text:** [`~/.claude/docs/rule-guides/question-presentation.md`](../docs/rule-guides/question-presentation.md); read it for `Needs you:` and handovers.
