# Test-IdeasLog

Keeps a project's ideas log as one small Markdown file per topic, so pull requests don't collide. A log in one file is where every pull request adds its line, so each merge leaves the others in conflict. With one file per topic nobody touches the same line. This script prints the files as one log in date order, and in CI it checks that each file is well formed and that the links between your documents lead somewhere.

It comes from [Vraki Atlas](https://github.com/Deovandski/vraki-atlas) (`tools/ideas-log.ts`), where every idea and what was decided about it is kept this way.

> [!IMPORTANT]
> The table's columns are `Date, Idea, From, Status, Why, Where`, and the statuses are `Decided, Proposed, Open, Replaced, Cut`. If yours are different, pass `--columns` and `--statuses`, or change `COLUMNS` and `STATUSES` at the top of the script.

## What it does / what it touches

- Reads every `.md` file in the folder except `README.md`. Changes nothing.
- **A file** is named after the day the topic came up, such as `2026-12-31-night-sky.md`, and has a heading and a table:

  ```markdown
  # The night sky

  | Date | Idea | From | Status | Why | Where |
  | --- | --- | --- | --- | --- | --- |
  | 2026-12-31 | A map of the stars | Sam | Decided | "Yes." | [02](../02-the-sky.md) |
  ```
- **`--check`** looks at the file names, the table's header, the number of cells, the dates and the statuses.
- **`--links`** also looks at every link in a folder's Markdown files that leads to another file. Links to websites aren't visited.

## Requirements

- Python 3.8 or newer. Nothing to install.
- Runs on Windows, macOS and Linux in [the repository's checks](../../.github/checks/), on small made-up files, at every change.

## Files

| File | What it is |
|---|---|
| [`Test-IdeasLog.py`](Test-IdeasLog.py) | The script |
| [`example-docs/`](example-docs/) | A made-up project: one design document and two ideas, with a README for the ideas folder |

## Setup

1. Copy `example-docs/ideas/README.md` into your own ideas folder, so people know the rules.
2. Copy the script into the repository (for example `tools/`) and add Option C to your checks.

If you have a log in one file today, cut it into one file per topic once. After that, nobody edits a shared file.

## How to run it

**Option A: read the whole log**

```bash
python3 Test-IdeasLog.py example-docs/ideas
python3 Test-IdeasLog.py example-docs/ideas --status Open      # only what nobody has answered
```

**Option B: save it as one file**

```bash
python3 Test-IdeasLog.py docs/ideas > docs/ideas-log.md        # for reading; don't commit it, or the conflicts are back
```

**Option C: check it, in GitHub Actions or before a commit**

```bash
python3 Test-IdeasLog.py docs/ideas --check --links docs
```

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `folder` | (required) | The folder with one file per topic |
| `--check` | off | Say what is wrong instead of printing the log |
| `--links FOLDER` | none | With `--check`: also check the links in every Markdown file of this folder |
| `--status STATUS` | all | Print only the ideas with this status. Repeat it for more |
| `--for-folder FOLDER` | the folder above the ideas | Where the printed log will be saved, so its links work from there |
| `--columns` | `Date,Idea,From,Status,Why,Where` | The table's columns. `Date` and `Status` have to be there |
| `--statuses` | `Decided,Proposed,Open,Replaced,Cut` | The statuses an idea can have |

## Reading the results

- Without `--check`: one Markdown table, oldest first.
- With `--check`: one line per problem, with the file, or `2 files, all whole`.
- Exit code 1 when `--check` finds a problem, 2 when a folder doesn't exist or an option is wrong, 0 otherwise.

## How to modify it

- **Your own rules:** `Log.problems()`. Vraki Atlas, for example, also checks there that its numbered design documents are all listed.
- **What counts as a link:** `LINK`. Code blocks and `inline code` are skipped.
