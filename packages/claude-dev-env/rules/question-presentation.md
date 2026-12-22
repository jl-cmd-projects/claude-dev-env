# Present questions clearly

Before an ask, brief the context once in chat, with visuals. A denied or repeated ask reuses the brief already on screen.

One question per item, no chat list: two or three choices, each a label and sentence. The picker alone lists the choices and their effects.

Question and choices go in the tool: Claude `AskUserQuestion`, Codex `request_user_input_async` or `request_user_input`. Honor mode rules; if unusable, ask in chat.

End with a card per item the user acts on: only a step your work stops without, never a merge or reply that stops nothing. While work runs, end with an `In progress:` list of what changed.

**Full text:** [`~/.claude/docs/rule-guides/question-presentation.md`](../docs/rule-guides/question-presentation.md); read it for `Needs you:` and handovers.
