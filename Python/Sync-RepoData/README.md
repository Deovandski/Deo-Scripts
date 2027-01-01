# Sync-RepoData

Copies chosen files from one repository into another, checks them, and keeps one pull request open with what changed. It is for data with one home, such as a world's towns and map, that other repositories need a copy of: once a day it looks at the home, and when something is new it opens a pull request that you look at and merge. The copy can't be edited by hand without the check noticing.

It comes from [#HusbandOutWorld](https://github.com/Deovandski/HusbandOutWorld), which gets its city views, maps and facts from [Vraki Atlas](https://github.com/Deovandski/vraki-atlas) this way.

> [!IMPORTANT]
> Copy `example-sync-data.json` as `sync-data.json` and change **everything** in it: `source` (`your-name/your-world`) and the sets of files. In `example-sync-data.yml`, change the time zone (marked `CHANGE THIS`). For the pull requests, turn on **Settings > Actions > General > Allow GitHub Actions to create and approve pull requests** in the repository that gets the files.

## What it does / what it touches

- **Runs in the repository that gets the files,** and writes only the files its config names, plus one small lock file per set beside the config. It never writes to `.git` or `.github`.
- **Copies, never runs.** Nothing from the other repository is started.
- **Checks before it writes.** Every file has to be whole: JSON that can be read, pictures that start and end as they should, no Git LFS pointers, no links, nothing over 20 MB. On top come the checks you write. A broken file stops its set and changes nothing.
- **One pull request per set.** The towns can wait while the map is merged, and one broken set doesn't hold back the others.
- **Deletes only what it brought.** A file that is gone from the source is removed here too; your own files in the same folder stay.
- **Closing a pull request is an answer:** the same files aren't offered again until something changes at the source.
- **It doesn't write over your work:** if the last commit on its branch isn't its own, the branch is left alone.

## Requirements

- Python 3.8 or newer and git. `--offer` also needs the `gh` command, which GitHub's runners have.
- The source has to be a public repository, or one that git can read where this runs.
- Copying runs on Windows, macOS and Linux in [the repository's checks](../../.github/checks/), and was tested on real repositories. The pull requests (`--offer`) were tried for real in GitHub Actions: opening one, updating it, leaving a closed one closed, and what happens while the setting above is off.

## Files

| File | What it is |
|---|---|
| [`Sync-RepoData.py`](Sync-RepoData.py) | The script |
| [`example-sync-data.json`](example-sync-data.json) | An example config with two sets |
| [`example-sync-data.yml`](example-sync-data.yml) | A GitHub Actions workflow that runs it once a day |

## Setup

All in the repository that gets the files:

1. Copy the script to `tools/Sync-RepoData.py`.
2. Copy `example-sync-data.json` to `sync-data.json` and write your own sets.
3. Try it on your computer with Option A, then Option B, and commit what it brought.
4. Copy `example-sync-data.yml` to `.github/workflows/sync-data.yml`, and turn on the setting above.
5. Add Option C to your checks, so a copy that somebody edits by hand is noticed. It fails until the first copy is merged.

## How to run it

**Option A: look first, write nothing**

```bash
python3 tools/Sync-RepoData.py sync-data.json --dry-run
```

**Option B: copy the newest files into your working copy**

```bash
python3 tools/Sync-RepoData.py sync-data.json
python3 tools/Sync-RepoData.py sync-data.json --from ../your-world     # from a clone on this computer
```

**Option C: is every copy here whole and untouched?** No network needed, so it suits every pull request's checks.

```bash
python3 tools/Sync-RepoData.py sync-data.json --check
```

**Option D: once a day, with pull requests.** Use `example-sync-data.yml`. You can also start it by hand under **Actions > Sync data > Run workflow**.

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `config` | (required) | The config file |
| `--from FOLDER` | GitHub | Copy from a clone on this computer |
| `--set NAME` | all | Only this set. Repeat it for more |
| `--dry-run` | off | Say what would change, and write nothing |
| `--check` | off | Only check the copies that are here |
| `--offer` | off | Copy, then open or update one pull request per set. Needs a clean checkout |
| `--base BRANCH` | the one checked out | Where `--offer`'s pull requests go |

**The config:**

| Field | What it is |
|---|---|
| `source` | The repository the files come from, `owner/name` or an address |
| `ref` | Optional: a branch or tag of it |
| `sets` | One or more, each with the fields below |
| `name` | Small letters, numbers and dashes |
| `title`, `note` | Optional: for the pull request |
| `branch` | Optional: `sync/<name>` if left out |
| `copy` | What goes where: `from` and `to`, each a file or a folder. For a folder, `only` and `except` choose files by pattern |
| `check` | Optional: more checks on the JSON files that match `files` (see below) |
| `max_mb` | Optional: the most one file may weigh, 20 if left out |
| `start` | Optional: workflows to start on the new branch, such as `["check.yml"]`. On a pull request that a workflow opens, GitHub holds your checks back until you press **Approve and run**; the ones named here run without that. Each one needs `workflow_dispatch` |

| In a `check` | What it asks |
|---|---|
| `files`, `except` | Which of the copied files it is about, by pattern: their paths here, such as `data/towns/*.json` |
| `at_least` | How many files have to match. 1 if left out |
| `format` | The file's `format` field has to be this number. A new format then waits for you instead of breaking your game |
| `need` | Fields that have to be there, such as `scale.km_per_px` |
| `names_files` | Fields that name other files, such as `pictures.*.file`. Each has to be there too |

## Reading the results

- One line per set, then one per file that is new, changed or deleted. `--offer` prints the address of each pull request.
- **The lock file** (`sync-data.towns.lock.json`) says which commit the files came from and has a checksum for each. Commit it, and don't edit it.
- Exit code 0 when all is well; 1 when a set is broken or, with `--check`, a copy isn't whole; 2 when the config isn't right or git fails.

## How to modify it

- **More kinds of files to look into:** `SIGNS` has how each kind of picture starts.
- **Checks that a pattern can't say:** add them to `problems()`. It gets every file of the set and gives back what is wrong, in words.
- **Who the commits are from:** `BOT`.
- **Data that doesn't need your eye** each time is simpler with [Import-RepoData](../Import-RepoData/), which gathers it fresh at every build and commits nothing.
