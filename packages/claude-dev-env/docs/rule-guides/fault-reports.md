Back to the [rules index](../../rules/index.md).

# Fault reports

**When this applies:** The user names something wrong, in any words: "the badge numbers are hard to read", "the icon is cut off", "the script crashes". The short sentence is the whole request. Do the steps below without asking whether to do them.

## Steps

1. **Trace the cause.** Find the code, prompt, or setting that made the fault, and name it with file and line.
2. **Fix by kind of fault.**
   - **Generated output**, such as a theme image, a page, or a report: add both layers below.
   - **Plain code**, such as a crash or a wrong result: fix the cause and add a test that fails without the fix. Search for the same cause in other code and fix each place in the same change. Add no repair step.
3. **Cover the whole class.** The named theme, page or crash is the example. For generated output, write the rule from what can be measured, with no name of one item in it.
4. **Put each change where its code lives.** List the open pull requests that hold the file with the command below. When one holds the code and the change is the same piece of work, commit to its branch, in a worktree on that branch. Open a new pull request for wholly new code or a separate slice. Each layer can have a different owner.

   ```bash
   gh pr list --state open --limit 1000 --json number,headRefName,changedFiles,files --jq '.[] | select(.changedFiles > (.files | length) or any(.files[]; .path == "<path>")) | "\(.number) \(.headRefName) \(.changedFiles)"'
   ```

   The last number is how many files the pull request changes. GitHub lists only 100 of them, so a bigger one is always printed. The list names new paths only, so when nothing matches a file that may have moved, check the likely ones with the call below. Read all of its files with `gh api --paginate "repos/<owner>/<repo>/pulls/<number>/files" --jq '.[] | .filename, (.previous_filename // empty)'`.

   A cloud session refuses the list command above. There, list the open numbers with `gh api --paginate "repos/<owner>/<repo>/pulls?state=open&per_page=100" --jq '.[].number'`, and read each one's files the same way.

A question that names a fault, such as "why are the badge numbers black?", is a fault report too. Answer it, then do the steps. Any other question gets only an answer.

A correction of how the agent works follows the [correction lens](correction-lens.md).

## When you cannot commit to the owning branch

- **Another session is working on it.** Each file has one writer, so leave the branch alone and send that session the change: the cause, the files and the patch. When you cannot reach it, leave the same text as a comment on its pull request. Tell the user where the change went, and go on with the parts that touch other files.
- **You cannot push to it**, such as a fork or a protected branch. Leave the patch as a comment on its pull request. When the fix cannot wait, open a new pull request on `main` that names the first one.

## The two layers for generated output

| Layer | When it runs | What it does |
|---|---|---|
| Prevent | Before the output is made | Changes the choice at its source, such as the color rule, the prompt, or the size, so the fault does not appear |
| Repair | After the output is made | Measures the finished output, and on a fault makes a new choice, builds that output again, and measures it again |

A check that only reports the fault is half of the repair layer. Use the check and repair steps the pipeline already has before adding one.

The repository's own rules decide which checks its pipeline may add. Where they forbid one, fix the source, check the finished output once, and tell the user which layer is missing and why.

Show each layer you added working: the prevent step on the input that made the fault, and the repair step on the faulty output itself.

**Enforcement:** `hooks/session/tracking_nudge.py` and `hooks/advisory/owning_pull_request_note.py` add notes and refuse nothing.
