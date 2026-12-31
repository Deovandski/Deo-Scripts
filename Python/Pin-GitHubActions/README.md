# Pin-GitHubActions

Pins the GitHub Actions in a repository's workflows to exact commits. `uses: actions/checkout@v7` runs whatever the `v7` tag points at today, and a tag can be moved, by the action's owner or by someone who took over their account. The workflow would then run the new code with your repository's token. A full commit hash can't be moved. The script rewrites each line as the commit with the release in a comment, can move pinned actions to newer releases later, and has a check for CI:

```yaml
- uses: actions/checkout@v7
- uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
```

It comes from Sinoi the Fisherman's build ([#366](https://github.com/Deovandski/Sinoi-the-fisherman/pull/366)).

> [!IMPORTANT]
> Nothing to change in the script. Run it without `--write` first: it only reports. A pinned action no longer updates by itself, so run `--update` now and then (GitHub retires old Node versions, and actions fix bugs).

## What it does / what it touches

- Reads `.github/workflows/*.yml` and `*.yaml`, and `action.yml` files under `.github/actions/`.
- For each `uses: owner/repo@ref` that isn't a commit hash, asks GitHub which commit that tag or branch is (`git ls-remote`, no token needed) and finds the most exact release tag on that commit (`v7.0.1` rather than `v7`).
- With `--write`, rewrites those lines in place. Nothing else in the file changes. Without it, it only prints what would change.
- With `--update`, looks at actions that are already pinned, reads the release in the comment, and moves them to the newest release of the **same major version**. A new major version is a change you make by hand (write `@v8`, then `--write`).
- Leaves alone: actions in the repository itself (`uses: ./...`), Docker images (`uses: docker://...`), and a pinned line with no release in its comment.

## Requirements

- Python 3.8 or newer and git.
- A connection to github.com (not for `--check`).
- Tested on Linux. `--check` also runs on Windows and macOS in [the repository's checks](../../.github/checks/); looking up releases on GitHub hasn't been tried there.

## Setup

None. Run it from the repository, or pass `--repo`. To use the check in CI, copy the script into the repository (for example `tools/`).

## How to run it

**Option A: see what would change (safe, writes nothing)**

```bash
cd ~/code/my-repo
python3 Pin-GitHubActions.py
```

**Option B: pin everything that isn't pinned**

```bash
python3 Pin-GitHubActions.py --write
git diff .github
```

**Option C: newer releases of pinned actions**

```bash
python3 Pin-GitHubActions.py --update            # report
python3 Pin-GitHubActions.py --update --write    # change the files
```

**Option D: a CI check (no network)**

```yaml
- run: python3 tools/Pin-GitHubActions.py --check
```

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `--repo` | the current folder | The repository |
| `--write` | off | Change the workflow files (otherwise it only reports) |
| `--update` | off | Also move pinned actions to the newest release of their major version |
| `--check` | off | Exit 1 if any action isn't pinned to a commit; reads only the files |

## Reading the results

- One line per change: `file:line: action@old -> commit # release`.
- `--check` prints the unpinned lines and exits 1, or `N actions in M files, all pinned to a commit.`
- Exit code 1 also means a tag or branch wasn't found, or `git ls-remote` couldn't reach the action's repository.
- After `--write`, read the diff before committing: you are choosing the code your workflows run.

## How to modify it

- **Which files it reads:** `workflow_files()`.
- **What a `uses:` line looks like:** the `USES` regex at the top. It keeps the indentation, a leading `- ` and quotes.
- **Which release `--update` picks:** `newest_in_major()`. Change it to cross major versions if you want that, but read the action's release notes first.
- It doesn't check that a commit belongs to the action's own repository rather than a fork; `git ls-remote` on the real repository only lists its own tags, so pins it writes are fine, but it won't spot a strange hash someone typed by hand.
- The same script lives in Sinoi the Fisherman as `tools/pin_actions.py`. A fix here goes there too.
