# Get-GitHistoryStats

Works out the numbers behind each version of a git repository. Each version runs between two commits, and for each one it reports:

- start and end dates and days;
- commits in the version and since the start;
- merged pull requests;
- issues opened and closed in those days;
- lines of code by file pattern;
- how many files match a pattern;
- the length of any list in a JSON data file (fish, levels, cards…).

You list the versions and what to count in a small JSON file. It prints the numbers, or saves them into that file for a website's history page. It comes from Sinoi the Fisherman's History page ([#232](https://github.com/Deovandski/Sinoi-the-fisherman/issues/232)).

> [!IMPORTANT]
> Copy `example-versions.json` and change it for your repository: `github` (owner/repo, for the issue counts), each version's `from` and `to` commits, and the `lines`, `files` and `json_counts` you want. The example is set up for Sinoi the Fisherman.

## What it does / what it touches

- Reads the repository with git only (`log`, `rev-list`, `grep`, `ls-tree`, `show`). It never changes the repository.
- Asks GitHub for every issue through the `gh` CLI when `github` is set, and leaves pull requests out of those counts. If `gh` can't reach GitHub, issue counts are skipped, or kept as they were with `--write`, and it prints a warning.
- Prints JSON by default. With `--write` it rewrites the versions file, adding a `stats` block to each version. A finished version (one with a `to`) keeps its numbers unless you pass `--refresh`, so only the current version (`"to": null`, which means HEAD) is counted again.

How each number is counted:

| Number | How |
|---|---|
| `start`, `end`, `days` | Commit dates of `from` and `to` (or HEAD) |
| `commits` | Every commit from `from` to `to`, including branch commits merged in |
| `commits_total` | Every commit up to `to` |
| `pull_requests` | First-parent commits named `Merge pull request #N`, or ending in `(#N)` for squash merges |
| `issues_opened` / `issues_closed` / `issues_total` | Issues opened or closed between the commit before `from` and `to`, and all issues opened by `to` |
| `lines_<name>` | Lines in files matching the patterns, at `to` |
| `<name>` (files) | Files matching the patterns, at `to` |
| `<name>` (json_counts) | Length of the list (or object) at that key in that JSON file, at `to` (0 if the file isn't there yet) |

## Requirements

- Python 3.8+ and git.
- **The full history:** a shallow clone undercounts, and the tool warns about it. Run `git fetch --unshallow`, or use `fetch-depth: 0` in GitHub Actions.
- Optional: the [GitHub CLI](https://cli.github.com/) (`gh`), signed in, or with `GH_TOKEN` set in CI, for issue counts. A private repository needs a token that can read issues (`issues: read` in Actions).
- Runs on Windows, macOS and Linux in [the repository's checks](../../.github/checks/), on small made-up files, at every change. The issue counts from `gh` aren't part of that.

## Files

| File | What it is |
|---|---|
| `Get-GitHistoryStats.py` | The tool |
| `example-versions.json` | A versions file to copy (Sinoi the Fisherman's) |

## Setup

1. Copy `example-versions.json` into your repository, for example as `tools/versions.json`.
2. Find each version's first and last commit on main. For example, `git log --first-parent --oneline main` shows where the version number changed.
3. Patterns are git globs: `*` stays inside one folder and `**` crosses folders. `site/*.html` doesn't match `site/de/index.html`. `game/**/*.gd` matches every `.gd` file under `game/`, at any depth, including `game/` itself.

## How to run it

**Option A: just look at the numbers**

```bash
cd ~/code/my-game
python3 Get-GitHistoryStats.py tools/versions.json
```

**Option B: save them into the file (for a website)**

```bash
python3 Get-GitHistoryStats.py tools/versions.json --write
```

**Option C: in CI, before each deploy, so the current version stays up to date**

```yaml
- uses: actions/checkout@v4
  with: { fetch-depth: 0 }
- run: python3 tools/Get-GitHistoryStats.py tools/versions.json --write
  env: { GH_TOKEN: "${{ github.token }}" }
```

**Option D: check that every version has its numbers (a CI check)**

```bash
python3 Get-GitHistoryStats.py tools/versions.json --check
```

Option A is the safe run: it only prints.

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `config` | (required) | The versions file |
| `--repo` | `.` | The git repository |
| `--write` | off | Save the numbers into the versions file instead of printing them |
| `--refresh` | off | With `--write`, count finished versions again too |
| `--check` | off | Exit 1 if a version has no `stats` yet; reads nothing from git |

Versions file keys:

| Key | What it is |
|---|---|
| `github` | `owner/repo`, for issue counts (leave it out to skip them) |
| `lines` | `{"name": [patterns]}`: lines of code, saved as `lines_<name>` |
| `files` | `{"name": [patterns]}`: how many files match |
| `json_counts` | `{"name": ["path/in/repo.json", "key.inside"]}`: length of that list; an empty key means the whole file |
| `versions` | `[{"id", "from", "to"}]`, oldest first; `to: null` is HEAD. Any other keys (title, summary, screenshots…) are kept as they are |

## Reading the results

- Printed: a JSON list of `{"id", "stats"}`.
- `--write`: the versions file with `stats` added to each version, plus one line listing each version's commit count.
- Warnings go to stderr: a shallow clone, or no issue access. Exit code 1 means `--check` found a version without numbers, or git failed (for example, a `from` or `to` commit that doesn't exist).

## How to modify it

- **What counts as a merged PR:** the `MERGE` regex at the top.
- **A new kind of count:** add it in `stats()`, next to the `lines`, `files` and `json_counts` loops. Helpers on `Repo` read any file at any commit (`git show <rev>:<path>`).
- **Issues:** `issues()` calls `gh api repos/<github>/issues`. Change the `--jq` filter to count by label, for example.
- `days` counts both the first and the last day, so a version that starts and ends on the same day is 1 day.
